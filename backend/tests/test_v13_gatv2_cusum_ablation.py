import tempfile

from app.ml.anomaly_detector import analyze_service_window, compute_cusum_change_point
from app.ml.gnn_engine import GNNRootCauseEngine
from app.ml.scenarios import build_scenario


def test_cusum_change_point_detection():
    baseline = [20.0, 21.0, 19.5, 20.5, 20.2, 19.8, 20.1, 20.4]
    full = baseline + [22.0, 48.0, 95.0, 140.0, 190.0]
    score, cp_idx = compute_cusum_change_point(baseline, full)
    assert score > 10.0
    assert cp_idx is not None and 8 <= cp_idx <= 11


def test_edge_featured_gatv2_loocv_and_checkpoint_rollback():
    with tempfile.TemporaryDirectory() as tmpdir:
        engine = GNNRootCauseEngine(artifacts_dir=tmpdir)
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

        res = engine.train_on_confirmed_incidents(samples=samples, feature_mode="T+LT", epochs=25)
        assert res["status"] == "completed"
        assert "cv_top1_accuracy" in res
        assert "checkpoint_name" in res and res["checkpoint_name"].startswith("gat_gcn_v")

        ckpts = engine.list_checkpoints()
        assert len(ckpts) >= 1
        assert engine.activate_checkpoint(ckpts[0]["filename"]) is True
        assert engine.active_checkpoint_name == ckpts[0]["filename"]


def test_edge_featured_gatv2_ranking_includes_cusum_and_architecture():
    with tempfile.TemporaryDirectory() as tmpdir:
        engine = GNNRootCauseEngine(artifacts_dir=tmpdir)
        scen = build_scenario("order_db_pool")
        anoms = {
            s: analyze_service_window(s, scen["metrics_series"][s][:14], scen["metrics_series"][s][14:])
            for s in scen["services"]
        }
        ranked = engine.rank_services(
            services=scen["services"],
            edges=scen["edges"],
            anomalies=anoms,
            logs_by_service={"order-service": scen["fault_logs"]},
            feature_mode="T+LT",
            top_k=3,
        )
        assert ranked["architecture"] == "Edge-Featured GATv2 + GCN"
        assert ranked["top_suspects"][0]["service"] == "order-service"
        assert ranked["top_suspects"][0]["cusum_score"] > 5.0
