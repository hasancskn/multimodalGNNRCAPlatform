import base64
import json
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any

import yaml
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_bus import get_redis_bus
from app.ml.drain_parser import DrainLogProcessor
from app.ml.pipeline import run_full_rca_pipeline
from app.ml.scenarios import DEFAULT_EDGES, SCENARIO_CATALOG, build_scenario
from app.ml.visual_renderer import get_visual_service
from app.models.entities import Incident, ModelConfiguration, ServiceEdge, ServiceNode
from app.schemas.dto import WorkbenchAnalyzeRequest, WorkbenchDrainPreviewRequest

router = APIRouter(prefix="/api/v1/workbench", tags=["workbench"])


def _parse_raw_log_lines(raw_text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for line in (raw_text or "").splitlines():
        clean = line.strip()
        if not clean:
            continue
        # Try JSONL line first
        if clean.startswith("{") and clean.endswith("}"):
            try:
                obj = json.loads(clean)
                entries.append(
                    {
                        "service_name": str(obj.get("service") or obj.get("service_name") or "app-service"),
                        "level": str(obj.get("level") or "INFO").upper(),
                        "raw_message": str(obj.get("message") or obj.get("msg") or clean),
                    }
                )
                continue
            except Exception:
                pass
        # Match: "12:00:01 ERROR [order-service] message..."
        m = re.match(r"^(?:\S+\s+)?(DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\s+\[([^\]]+)\]\s+(.*)$", clean, re.I)
        if m:
            entries.append({"level": m.group(1).upper(), "service_name": m.group(2).strip(), "raw_message": m.group(3).strip()})
            continue
        # Match: "[service-name] message..."
        m2 = re.match(r"^\[([^\]]+)\]\s+(.*)$", clean)
        if m2:
            lvl = "ERROR" if any(k in m2.group(2).lower() for k in ("error", "exception", "fail", "timeout", "oom", "503", "500")) else "INFO"
            entries.append({"level": lvl, "service_name": m2.group(1).strip(), "raw_message": m2.group(2).strip()})
            continue
        lvl = "ERROR" if any(k in clean.lower() for k in ("error", "exception", "fail", "timeout", "oom", "fatal", "503", "500")) else "INFO"
        entries.append({"level": lvl, "service_name": "uploaded-service", "raw_message": clean})
    return entries


def _parse_topology_text(text: str | None) -> tuple[list[str], list[dict[str, Any]]]:
    if not text or not text.strip():
        return [], []
    data = None
    try:
        data = json.loads(text)
    except Exception:
        try:
            data = yaml.safe_load(text)
        except Exception:
            raise HTTPException(status_code=400, detail="Topoloji metni geçerli JSON veya YAML olmalıdır.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Topoloji nesnesi 'nodes' ve/veya 'edges' içermelidir.")

    nodes: list[str] = []
    for n in data.get("nodes", []):
        if isinstance(n, str):
            nodes.append(n)
        elif isinstance(n, dict) and n.get("name"):
            nodes.append(str(n["name"]))
    edges: list[dict[str, Any]] = []
    for e in data.get("edges", []):
        if isinstance(e, dict):
            src = e.get("source") or e.get("source_service")
            dst = e.get("target") or e.get("target_service")
            if src and dst:
                edges.append(
                    {
                        "source_service": str(src),
                        "target_service": str(dst),
                        "call_rate": float(e.get("call_rate", 10.0)),
                        "avg_latency_ms": float(e.get("avg_latency_ms", 20.0)),
                        "error_rate": float(e.get("error_rate", 0.0)),
                    }
                )
                if str(src) not in nodes:
                    nodes.append(str(src))
                if str(dst) not in nodes:
                    nodes.append(str(dst))
    return nodes, edges


@router.get("/scenarios")
async def list_scenarios():
    return SCENARIO_CATALOG


@router.get("/scenarios/{scenario_id}")
async def get_scenario_payload(scenario_id: str):
    if scenario_id not in {s["id"] for s in SCENARIO_CATALOG}:
        raise HTTPException(status_code=404, detail="Senaryo bulunamadı.")
    scen = build_scenario(scenario_id)
    topology_obj = {
        "nodes": scen["services"],
        "edges": [{"source": e["source_service"], "target": e["target_service"]} for e in scen["edges"]],
    }
    return {
        "scenario_id": scen["scenario_id"],
        "title": scen["title"],
        "severity": scen["severity"],
        "ground_truth_service": scen["ground_truth_service"],
        "raw_logs": scen["raw_logs_text"],
        "topology_json": json.dumps(topology_obj, indent=2),
        "metrics_series": scen["metrics_series"],
    }


@router.post("/preview-drain")
async def preview_drain(payload: WorkbenchDrainPreviewRequest):
    entries = _parse_raw_log_lines(payload.raw_logs)
    proc = DrainLogProcessor(depth=4, sim_th=0.4)
    counts: Counter[tuple[str, int, str]] = Counter()
    errors: Counter[tuple[str, int, str]] = Counter()
    for e in entries:
        res = proc.parse_line(e["raw_message"])
        key = (e["service_name"], res.cluster_id, res.template)
        counts[key] += 1
        if e["level"] in {"ERROR", "FATAL", "CRITICAL", "WARN", "WARNING"}:
            errors[key] += 1

    templates = [
        {
            "service_name": svc,
            "cluster_id": cid,
            "template": tmpl,
            "count": cnt,
            "error_count": errors[(svc, cid, tmpl)],
        }
        for (svc, cid, tmpl), cnt in counts.most_common(30)
    ]
    return {
        "total_lines": len(entries),
        "unique_templates": len(counts),
        "compression_ratio": round(1.0 - (len(counts) / max(len(entries), 1)), 3),
        "templates": templates,
    }


@router.post("/upload-image")
async def upload_workbench_image(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Görsel dosyası 15 MB sınırını aşıyor.")
    vis = get_visual_service()
    try:
        url = vis.save_uploaded_screenshot(raw, file.filename or "clipboard.png")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"url": url, "filename": file.filename}


@router.post("/upload-image-base64")
async def upload_workbench_image_base64(payload: dict[str, Any]):
    b64 = str(payload.get("data_url") or "")
    if "," in b64:
        b64 = b64.split(",", 1)[1]
    try:
        raw = base64.b64decode(b64)
    except Exception:
        raise HTTPException(status_code=400, detail="Geçersiz base64 görsel verisi.")
    vis = get_visual_service()
    try:
        url = vis.save_uploaded_screenshot(raw, str(payload.get("filename") or "pasted.png"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"url": url}


@router.post("/analyze")
async def analyze_workbench(payload: WorkbenchAnalyzeRequest, db: AsyncSession = Depends(get_db)):
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    code = f"WB-{now.strftime('%Y')}-{uuid.uuid4().hex[:4].upper()}"

    services: list[str] = []
    edges: list[dict[str, Any]] = []
    metrics_series: dict[str, list[dict[str, Any]]] = {}
    baseline_logs: list[dict[str, Any]] = []
    fault_logs: list[dict[str, Any]] = []
    fault_start = 12
    fault_end = 21

    # Load base scenario if specified
    if payload.scenario_id and payload.scenario_id in {s["id"] for s in SCENARIO_CATALOG}:
        scen = build_scenario(payload.scenario_id)
        services = scen["services"]
        edges = scen["edges"]
        metrics_series = scen["metrics_series"]
        baseline_logs = scen["baseline_logs"]
        fault_logs = scen["fault_logs"]
        fault_start = scen["fault_start_idx"]
        fault_end = scen["fault_end_idx"]

    # Override / supplement with user-provided raw logs
    if payload.raw_logs and payload.raw_logs.strip():
        parsed_entries = _parse_raw_log_lines(payload.raw_logs)
        if parsed_entries:
            split = max(len(parsed_entries) // 3, 1)
            # Separate INFO baseline vs ERROR/WARN fault if no scenario metrics
            info_part = [e for e in parsed_entries if e["level"] in {"INFO", "DEBUG"}]
            err_part = [e for e in parsed_entries if e["level"] not in {"INFO", "DEBUG"}]
            if info_part and err_part:
                baseline_logs = info_part
                fault_logs = err_part
            else:
                baseline_logs = parsed_entries[:split]
                fault_logs = parsed_entries[split:]
            for e in parsed_entries:
                if e["service_name"] not in services:
                    services.append(e["service_name"])

    # Override topology if user specified JSON/YAML
    if payload.topology_text and payload.topology_text.strip():
        t_nodes, t_edges = _parse_topology_text(payload.topology_text)
        if t_nodes:
            services = list(dict.fromkeys(t_nodes + services))
        if t_edges:
            edges = t_edges

    # Fallback to DB topology if still empty
    if not services:
        db_nodes = (await db.execute(select(ServiceNode))).scalars().all()
        services = [n.name for n in db_nodes] or ["uploaded-service"]
    if not edges:
        db_edges = (await db.execute(select(ServiceEdge))).scalars().all()
        edges = [
            {
                "source_service": e.source_service,
                "target_service": e.target_service,
                "call_rate": e.call_rate,
                "avg_latency_ms": e.avg_latency_ms,
                "error_rate": e.error_rate,
            }
            for e in db_edges
            if e.source_service in services and e.target_service in services
        ] or [e for e in DEFAULT_EDGES if e["source_service"] in services and e["target_service"] in services]

    # Override metrics if explicitly provided
    if payload.metrics_json:
        metrics_series = payload.metrics_json
        max_len = max((len(v) for v in metrics_series.values()), default=20)
        fault_start = max(int(max_len * 0.55), 1)
        fault_end = max(max_len - 1, fault_start)
    elif not metrics_series:
        # Synthesize minimal log-derived telemetry series so Stage 0 + visual charts remain informative
        err_by_svc: Counter[str] = Counter(
            e["service_name"] for e in fault_logs if e["level"] in {"ERROR", "FATAL", "CRITICAL", "WARN"}
        )
        for svc in services:
            err_cnt = err_by_svc.get(svc, 0)
            series = []
            for i in range(16):
                in_fault = i >= 10
                series.append(
                    {
                        "timestamp": f"T-{16 - i}",
                        "p95_latency_ms": round(32.0 + (err_cnt * 65.0 if in_fault else 0.0), 2),
                        "error_rate_5xx": round(0.2 + (min(65.0, err_cnt * 4.5) if in_fault else 0.0), 2),
                        "cpu_cores": round(0.4 + (min(1.6, err_cnt * 0.08) if in_fault else 0.0), 3),
                        "anon_memory_mb": round(340.0 + (err_cnt * 18.0 if in_fault else 0.0), 2),
                        "db_pool_used": round(min(99.0, 25.0 + (err_cnt * 5.0 if in_fault else 0.0)), 2),
                        "request_rate": 150.0,
                        "metric_missing_ratio": 0.0,
                    }
                )
            metrics_series[svc] = series
        fault_start = 10
        fault_end = 15

    vlm_cfg = None
    if cfg:
        vlm_cfg = {
            "vlm_enabled": cfg.vlm_enabled,
            "vlm_base_url": cfg.vlm_base_url,
            "vlm_model_name": cfg.vlm_model_name,
            "vlm_api_key": cfg.vlm_api_key,
            "vlm_qlora_adapter": cfg.vlm_qlora_adapter,
        }

    result = await run_full_rca_pipeline(
        incident_code=code,
        services=services,
        edges=edges,
        metrics_series=metrics_series,
        baseline_logs=baseline_logs,
        fault_logs=fault_logs,
        fault_start_idx=fault_start,
        fault_end_idx=fault_end,
        feature_mode=payload.feature_mode or (cfg.active_feature_mode if cfg else "T+LT"),
        z_threshold=cfg.z_threshold if cfg else 3.5,
        window_seconds=cfg.window_seconds if cfg else 15,
        top_k=cfg.top_k if cfg else 3,
        gat_heads=cfg.gat_heads if cfg else 4,
        gat_hidden_dim=cfg.gat_hidden_dim if cfg else 32,
        manual_image_urls=payload.image_urls,
        vlm_config=vlm_cfg,
    )

    saved_incident_id = None
    if payload.save_as_incident:
        inc = Incident(
            code=code,
            title=payload.title or f"Workbench Analizi: {result['top_suspect_service']}",
            severity="high",
            status="open",
            trigger_source="workbench",
            detected_at=now,
            window_start=result["window_start"],
            window_end=result["window_end"],
            top_suspect_service=result["top_suspect_service"],
            feature_mode=result["feature_mode"],
            gnn_results_json=result["gnn_results"],
            template_diff_json=result["template_diff"],
            metrics_series_json=result["metrics_series"],
            topology_snapshot_json=result["topology_snapshot"],
            visual_channel=result["visual_channel"],
            visual_image_paths_json=result["visual_image_paths"],
            vlm_report_json=result["vlm_report"],
            vlm_engine_used=result["vlm_engine_used"],
        )
        db.add(inc)
        await db.commit()
        await db.refresh(inc)
        saved_incident_id = inc.id
        await get_redis_bus().publish_event(
            "incident_created",
            {
                "id": inc.id,
                "code": inc.code,
                "title": inc.title,
                "severity": inc.severity,
                "top_suspect_service": inc.top_suspect_service,
                "trigger_source": inc.trigger_source,
                "detected_at": inc.detected_at.isoformat(),
            },
        )

    return {
        "incident_id": saved_incident_id,
        "code": code,
        **result,
    }


@router.post("/compare-ab")
async def compare_ab_ablation(
    payload: WorkbenchAnalyzeRequest,
    mode_a: str = "T",
    mode_b: str = "T+LT",
    db: AsyncSession = Depends(get_db),
):
    """Side-by-side A/B ablation comparison (default: T vs T+LT) on the same Workbench input."""
    import time

    req_a = payload.model_copy(update={"feature_mode": mode_a, "save_as_incident": False})
    req_b = payload.model_copy(update={"feature_mode": mode_b, "save_as_incident": False})

    t0 = time.perf_counter()
    res_a = await analyze_workbench(req_a, db=db)
    lat_a = round((time.perf_counter() - t0) * 1000.0, 2)

    t1 = time.perf_counter()
    res_b = await analyze_workbench(req_b, db=db)
    lat_b = round((time.perf_counter() - t1) * 1000.0, 2)

    def summarize(res: dict, mode: str, latency_ms: float) -> dict:
        suspects = res.get("gnn_results", {}).get("top_suspects", [])
        return {
            "mode": mode,
            "top_suspect": res.get("top_suspect_service"),
            "confidence": res.get("vlm_report", {}).get("confidence", 0.0),
            "fault_category": res.get("vlm_report", {}).get("fault_category", ""),
            "node_features_dim": res.get("gnn_results", {}).get("node_features_dim", 0),
            "token_savings_pct": res.get("vlm_report", {}).get("estimated_token_savings_pct", 0.0),
            "pipeline_latency_ms": latency_ms,
            "top_suspects": suspects,
        }

    return {
        "mode_a": summarize(res_a, mode_a, lat_a),
        "mode_b": summarize(res_b, mode_b, lat_b),
        "top1_agreement": res_a.get("top_suspect_service") == res_b.get("top_suspect_service"),
    }
