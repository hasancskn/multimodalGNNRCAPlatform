from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.ml.anomaly_detector import ServiceAnomalySummary, analyze_service_window
from app.ml.drain_parser import DrainLogProcessor, compute_template_diff
from app.ml.gnn_engine import GNNRootCauseEngine, get_gnn_engine
from app.ml.visual_renderer import VisualAcquisitionService, get_visual_service
from app.ml.vlm_client import VLMProvider, get_vlm_provider


async def run_full_rca_pipeline(
    incident_code: str,
    services: list[str],
    edges: list[dict[str, Any]],
    metrics_series: dict[str, list[dict[str, Any]]],
    baseline_logs: list[dict[str, Any]],
    fault_logs: list[dict[str, Any]],
    fault_start_idx: int,
    fault_end_idx: int,
    feature_mode: str = "T+LT",
    z_threshold: float = 3.5,
    window_seconds: int = 15,
    top_k: int = 3,
    gat_heads: int = 4,
    gat_hidden_dim: int = 32,
    manual_image_urls: list[str] | None = None,
    grafana_config: dict[str, Any] | None = None,
    vlm_config: dict[str, Any] | None = None,
    gnn_engine: GNNRootCauseEngine | None = None,
    visual_service: VisualAcquisitionService | None = None,
    vlm_provider: VLMProvider | None = None,
) -> dict[str, Any]:
    """
    Executes the complete Two-Stage + Online-Triggered Multimodal RCA Pipeline:
      Stage 0: 15s sliding-window Robust Z-Score (Median+MAD), metric_missing_ratio, cgroup v2 anon slope
      Stage 1: Drain3 template mining + comparative GAT / GCN / Robust Z / Personalized PageRank isolation
      Stage 2: 3-Channel Visual Acquisition + VLM / Deterministic CV Multimodal Synthesis
    """
    gnn = gnn_engine or get_gnn_engine()
    vis = visual_service or get_visual_service()
    vlm = vlm_provider or get_vlm_provider()

    # Ensure all mentioned services exist in list
    svc_set = list(dict.fromkeys(services + list(metrics_series.keys())))
    if not svc_set:
        svc_set = ["unknown-service"]

    # Stage 0: Per-service window anomaly analysis
    anomalies: dict[str, ServiceAnomalySummary] = {}
    for svc in svc_set:
        series = metrics_series.get(svc, [])
        base_slice = series[:fault_start_idx] if fault_start_idx > 0 else series[: max(len(series) // 2, 1)]
        fault_slice = series[fault_start_idx : fault_end_idx + 1] if series else []
        anomalies[svc] = analyze_service_window(
            service_name=svc,
            baseline_samples=base_slice,
            fault_samples=fault_slice,
            z_threshold=z_threshold,
            window_seconds=window_seconds,
        )

    # Stage 1a: Drain3 template mining & baseline-vs-fault template diff
    proc = DrainLogProcessor(depth=4, sim_th=0.4)
    template_diff = compute_template_diff(baseline_logs, fault_logs, processor=proc, top_n=12)

    logs_by_service: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in fault_logs:
        s = str(item.get("service_name") or item.get("service") or svc_set[0])
        logs_by_service[s].append(item)

    # Stage 1b: GNN + Multi-Method Node Scoring & Top-K Isolation
    gnn_results = gnn.rank_services(
        services=svc_set,
        edges=edges,
        anomalies=anomalies,
        logs_by_service=logs_by_service,
        feature_mode=feature_mode,
        top_k=top_k,
        gat_heads=gat_heads,
        gat_hidden_dim=gat_hidden_dim,
    )

    top_suspects = gnn_results["top_suspects"]
    top_suspect = top_suspects[0]["service"] if top_suspects else svc_set[0]

    # Collect 1-hop neighbors of top suspect for dashboard plotting
    neighbors: list[str] = []
    for e in edges:
        src = e.get("source_service") or e.get("source")
        dst = e.get("target_service") or e.get("target")
        if src == top_suspect and dst:
            neighbors.append(dst)
        elif dst == top_suspect and src:
            neighbors.append(src)
    neighbors = list(dict.fromkeys(neighbors))

    # Stage 2a: 3-Channel Visual Acquisition
    image_urls: list[str] = []
    visual_channel = "synthetic_renderer"

    if manual_image_urls:
        image_urls.extend(manual_image_urls)
        visual_channel = "manual_upload"

    if grafana_config and grafana_config.get("base_url") and grafana_config.get("dashboard_uid"):
        graf_url = await vis.capture_grafana_snapshot(
            grafana_url=grafana_config["base_url"],
            api_token=grafana_config.get("token", ""),
            dashboard_uid=grafana_config["dashboard_uid"],
            service_name=top_suspect,
        )
        if graf_url:
            image_urls.insert(0, graf_url)
            visual_channel = "grafana_snapshot" if not manual_image_urls else "grafana+manual"

    # Always render synthetic 4-panel dashboard if telemetry exists and no grafana screenshot was captured
    if metrics_series and any(len(v) > 0 for v in metrics_series.values()):
        synth_url = vis.render_synthetic_dashboard(
            incident_code=incident_code,
            suspect_service=top_suspect,
            neighbors=neighbors,
            metrics_series=metrics_series,
            fault_start_idx=fault_start_idx,
            fault_end_idx=fault_end_idx,
        )
        if visual_channel == "manual_upload":
            image_urls.append(synth_url)
            visual_channel = "manual+synthetic"
        elif visual_channel == "synthetic_renderer":
            image_urls.append(synth_url)

    # Stage 2b: Multimodal VLM / Deterministic Fallback Synthesis
    vlm_report = await vlm.analyze_incident(
        top_suspects=top_suspects,
        anomalies=anomalies,
        template_diff=template_diff,
        edges=edges,
        image_urls=image_urls,
        total_services=len(svc_set),
        total_logs=len(baseline_logs) + len(fault_logs),
        vlm_config=vlm_config,
    )

    # Build topology snapshot with anomaly & GAT probability per node
    node_probs = gnn_results.get("node_probabilities", {})
    topology_snapshot = {
        "nodes": [
            {
                "name": s,
                "anomaly_score": anomalies[s].composite_z,
                "gat_probability": node_probs.get(s, 0.0),
                "metric_missing_ratio": anomalies[s].metric_missing_ratio,
                "anon_memory_slope": anomalies[s].anon_memory_slope_mb_per_min,
                "is_anomalous": anomalies[s].is_anomalous,
                "is_top_suspect": s == top_suspect,
                "trigger_reasons": anomalies[s].trigger_reasons,
            }
            for s in svc_set
        ],
        "edges": gnn_results.get("attention_edges", []),
    }

    now = datetime.now(timezone.utc)
    return {
        "top_suspect_service": top_suspect,
        "feature_mode": feature_mode,
        "gnn_results": gnn_results,
        "template_diff": template_diff,
        "metrics_series": metrics_series,
        "topology_snapshot": topology_snapshot,
        "visual_channel": visual_channel,
        "visual_image_paths": image_urls,
        "vlm_report": vlm_report,
        "vlm_engine_used": vlm_report.get("engine_used", "deterministic_cv_fallback"),
        "fault_window": {"start_idx": fault_start_idx, "end_idx": fault_end_idx},
        "window_start": now - timedelta(seconds=(fault_end_idx - fault_start_idx + 1) * window_seconds),
        "window_end": now,
    }
