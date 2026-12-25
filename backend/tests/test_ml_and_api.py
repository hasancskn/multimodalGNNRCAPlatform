import os
import tempfile
from pathlib import Path

import pytest

from app.ml.anomaly_detector import (
    analyze_service_window,
    compute_anon_memory_slope,
    compute_robust_z_score,
)
from app.ml.drain_parser import DrainLogProcessor, build_log_feature_matrix, compute_template_diff
from app.ml.gnn_engine import GNNRootCauseEngine
from app.ml.pipeline import run_full_rca_pipeline
from app.ml.scenarios import build_scenario
from app.ml.visual_renderer import VisualAcquisitionService
from app.ml.vlm_client import VLMProvider


def test_robust_z_score_formula_and_clipping():
    baseline = [20.0, 22.0, 21.0, 19.0, 20.5, 21.5]
    # Normal value should stay close to 0
    z_norm = compute_robust_z_score(21.0, baseline)
    assert -1.0 < z_norm < 1.0
    # Extreme spike should trigger strong positive z and clip at 100
    z_spike = compute_robust_z_score(100000.0, baseline)
    assert z_spike == 100.0
    z_drop = compute_robust_z_score(-100000.0, baseline)
    assert z_drop == -100.0


def test_anon_memory_slope_and_missing_ratio():
    slope = compute_anon_memory_slope([0, 60, 120, 180], [300.0, 340.0, 380.0, 420.0])
    assert abs(slope - 40.0) < 0.1

    base = [{"p95_latency_ms": 20.0, "error_rate_5xx": 0.1, "cpu_cores": 0.3, "anon_memory_mb": 300.0, "db_pool_used": 20.0, "request_rate": 100.0}] * 6
    fault_down = [{"p95_latency_ms": None, "error_rate_5xx": None, "cpu_cores": None, "anon_memory_mb": None, "db_pool_used": None, "request_rate": None, "metric_missing_ratio": 0.9}] * 4
    summary = analyze_service_window("api-gateway", base, fault_down)
    assert summary.metric_missing_ratio >= 0.9
    assert summary.is_anomalous is True


def test_drain3_template_mining_and_feature_modes():
    proc = DrainLogProcessor(depth=4, sim_th=0.4)
    r1 = proc.parse_line("Connection failed for user 10.244.1.15 tx=a1b2c3d4-1111-4222-8333-1234567890ab in 3012ms")
    r2 = proc.parse_line("Connection failed for user 10.244.1.99 tx=deadbeef-2222-4333-9444-abcdef123456 in 4120ms")
    assert r1.cluster_id == r2.cluster_id
    assert "<IP>" in r1.template
    assert "<UUID>" in r1.template

    services = ["order-service", "checkout-service", "api-gateway"]
    logs_map = {
        "order-service": [{"level": "ERROR", "raw_message": "HikariPool-1 connection pool exhausted active=50/50"}],
        "checkout-service": [{"level": "WARN", "raw_message": "Upstream timeout calling order-service"}],
        "api-gateway": [{"level": "INFO", "raw_message": "HTTP 200 OK"}],
    }
    for mode in ("T", "T+LC", "T+LT"):
        mat, meta = build_log_feature_matrix(services, logs_map, feature_mode=mode)
        assert mat.shape[0] == 3
        assert meta["mode"] == mode

    diff = compute_template_diff(
        [{"service_name": "order-service", "level": "INFO", "raw_message": "OK 200"}],
        [{"service_name": "order-service", "level": "ERROR", "raw_message": "HikariPool-1 exhausted"}],
    )
    assert len(diff) >= 1
    assert diff[0]["is_novel"] is True


@pytest.mark.asyncio
async def test_full_multimodal_pipeline_all_three_scenarios():
    with tempfile.TemporaryDirectory() as tmpdir:
        vis = VisualAcquisitionService(media_dir=tmpdir)
        vlm = VLMProvider(visual_service=vis)
        gnn = GNNRootCauseEngine(artifacts_dir=tmpdir)

        for scen_id, expected_rc in [
            ("order_db_pool", "order-service"),
            ("gateway_down", "api-gateway"),
            ("inventory_memory_leak", "inventory-service"),
        ]:
            scen = build_scenario(scen_id)
            res = await run_full_rca_pipeline(
                incident_code=f"TEST-{scen_id}",
                services=scen["services"],
                edges=scen["edges"],
                metrics_series=scen["metrics_series"],
                baseline_logs=scen["baseline_logs"],
                fault_logs=scen["fault_logs"],
                fault_start_idx=scen["fault_start_idx"],
                fault_end_idx=scen["fault_end_idx"],
                feature_mode="T+LT",
                gnn_engine=gnn,
                visual_service=vis,
                vlm_provider=vlm,
            )
            assert res["top_suspect_service"] == expected_rc, f"{scen_id} expected {expected_rc}, got {res['top_suspect_service']}"
            assert len(res["visual_image_paths"]) >= 1
            img_name = Path(res["visual_image_paths"][0]).name
            assert (Path(tmpdir) / img_name).exists()

            rep = res["vlm_report"]
            for key in (
                "root_cause_service",
                "confidence",
                "fault_category",
                "visual_findings",
                "log_evidence",
                "propagation_chain",
                "remediation_steps",
                "estimated_token_savings_pct",
                "inference_latency_ms",
            ):
                assert key in rep
            assert rep["root_cause_service"] == expected_rc


def test_human_in_the_loop_gat_retraining():
    with tempfile.TemporaryDirectory() as tmpdir:
        gnn = GNNRootCauseEngine(artifacts_dir=tmpdir)
        samples = []
        for scen_id in ("order_db_pool", "gateway_down", "inventory_memory_leak"):
            scen = build_scenario(scen_id)
            anoms = {
                s: analyze_service_window(s, scen["metrics_series"][s][:14], scen["metrics_series"][s][14:])
                for s in scen["services"]
            }
            samples.append(
                {
                    "services": scen["services"],
                    "edges": scen["edges"],
                    "anomalies": anoms,
                    "logs_by_service": {scen["ground_truth_service"]: scen["fault_logs"]},
                    "ground_truth_service": scen["ground_truth_service"],
                }
            )
        train_res = gnn.train_on_confirmed_incidents(samples=samples, feature_mode="T+LT", epochs=25)
        assert train_res["status"] == "completed"
        assert train_res["samples_used"] == 3
        assert train_res["top1_accuracy"] >= 0.66
        assert gnn.is_trained is True
        assert os.path.exists(gnn.checkpoint_path)


def test_drain3_file_persistence_preserves_cluster_ids():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_path = os.path.join(tmpdir, "drain3_state.bin")
        p1 = DrainLogProcessor(depth=4, sim_th=0.4, persistence_path=state_path)
        res1 = p1.parse_line("HikariPool-1 connection timeout after 30001ms host=10.0.0.1")
        p1.save_state()
        assert os.path.exists(state_path)

        # Simulate container restart by creating a new DrainLogProcessor reading the persisted file
        p2 = DrainLogProcessor(depth=4, sim_th=0.4, persistence_path=state_path)
        res2 = p2.parse_line("HikariPool-1 connection timeout after 30099ms host=10.0.0.8")
        assert res2.cluster_id == res1.cluster_id
        assert "<IP>" in res2.template

