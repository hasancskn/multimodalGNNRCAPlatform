from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

DEFAULT_SERVICES = [
    {"name": "edge-ingress", "namespace": "production", "tier": "edge", "language": "nginx", "host": "ocp-worker-01"},
    {"name": "api-gateway", "namespace": "production", "tier": "gateway", "language": "go", "host": "ocp-worker-01"},
    {"name": "auth-service", "namespace": "production", "tier": "core", "language": "go", "host": "ocp-worker-02"},
    {"name": "checkout-service", "namespace": "production", "tier": "core", "language": "java", "host": "ocp-worker-02"},
    {"name": "order-service", "namespace": "production", "tier": "core", "language": "java", "host": "ocp-worker-03"},
    {"name": "inventory-service", "namespace": "production", "tier": "core", "language": "python", "host": "ocp-worker-03"},
    {"name": "payment-service", "namespace": "production", "tier": "core", "language": "java", "host": "ocp-worker-04"},
    {"name": "postgres-orders", "namespace": "data", "tier": "database", "language": "postgres", "host": "db-primary-01"},
]

DEFAULT_EDGES = [
    {"source_service": "edge-ingress", "target_service": "api-gateway", "call_rate": 420.0, "avg_latency_ms": 8.5, "error_rate": 0.1},
    {"source_service": "api-gateway", "target_service": "auth-service", "call_rate": 380.0, "avg_latency_ms": 11.2, "error_rate": 0.05},
    {"source_service": "api-gateway", "target_service": "checkout-service", "call_rate": 210.0, "avg_latency_ms": 28.4, "error_rate": 0.1},
    {"source_service": "api-gateway", "target_service": "inventory-service", "call_rate": 165.0, "avg_latency_ms": 19.0, "error_rate": 0.08},
    {"source_service": "checkout-service", "target_service": "order-service", "call_rate": 195.0, "avg_latency_ms": 34.0, "error_rate": 0.12},
    {"source_service": "checkout-service", "target_service": "payment-service", "call_rate": 180.0, "avg_latency_ms": 42.5, "error_rate": 0.05},
    {"source_service": "order-service", "target_service": "inventory-service", "call_rate": 190.0, "avg_latency_ms": 22.0, "error_rate": 0.07},
    {"source_service": "order-service", "target_service": "postgres-orders", "call_rate": 310.0, "avg_latency_ms": 9.8, "error_rate": 0.02},
]


def _make_baseline_point(rng: np.random.Generator, ts: str, scale: float = 1.0) -> dict[str, Any]:
    return {
        "timestamp": ts,
        "p95_latency_ms": round(float(28.0 * scale + rng.normal(0, 2.5)), 2),
        "error_rate_5xx": round(float(max(0.05, 0.18 + rng.normal(0, 0.05))), 3),
        "cpu_cores": round(float(max(0.12, 0.45 * scale + rng.normal(0, 0.04))), 3),
        "anon_memory_mb": round(float(320.0 * scale + rng.normal(0, 5.0)), 2),
        "db_pool_used": round(float(np.clip(28.0 + rng.normal(0, 3.0), 5.0, 99.0)), 2),
        "request_rate": round(float(max(20.0, 180.0 * scale + rng.normal(0, 8.0))), 2),
        "metric_missing_ratio": 0.0,
    }


def build_scenario(scenario_id: str) -> dict[str, Any]:
    """
    Generate realistic seminar RCA scenarios with 24 x 15s windows (14 baseline + 10 fault),
    multi-service telemetry, Drain3-ready logs, and dependency topology.
    """
    rng = np.random.default_rng(abs(hash(scenario_id)) % (2**32))
    n_points = 24
    fault_start = 14
    fault_end = 23
    now = datetime.now(timezone.utc)
    timestamps = [
        (now - timedelta(seconds=(n_points - 1 - i) * 15)).strftime("%H:%M:%S")
        for i in range(n_points)
    ]

    services = [s["name"] for s in DEFAULT_SERVICES]
    edges = [dict(e) for e in DEFAULT_EDGES]
    metrics_series: dict[str, list[dict[str, Any]]] = {}
    baseline_logs: list[dict[str, Any]] = []
    fault_logs: list[dict[str, Any]] = []

    for svc in services:
        scale = 1.15 if svc in {"api-gateway", "order-service"} else 0.95
        metrics_series[svc] = [_make_baseline_point(rng, timestamps[i], scale) for i in range(n_points)]
        for k in range(5):
            baseline_logs.append(
                {
                    "service_name": svc,
                    "level": "INFO",
                    "raw_message": f"Handled HTTP request req_id=9f8e7d6c-1234-4abc-9def-00000000000{k} from 10.244.1.{10 + k} in {24 + k}ms status=200",
                }
            )

    if scenario_id == "order_db_pool":
        title = "Order Servisi DB Bağlantı Havuzu Tükenmesi ve Gateway Yayılımı"
        severity = "critical"
        ground_truth = "order-service"
        for i in range(fault_start, n_points):
            step = i - fault_start + 1
            # Root cause: order-service DB pool exhaustion -> extreme latency & 5xx
            metrics_series["order-service"][i]["db_pool_used"] = round(min(99.8, 86.0 + step * 1.6), 2)
            metrics_series["order-service"][i]["p95_latency_ms"] = round(1450.0 + step * 140.0 + rng.normal(0, 35), 2)
            metrics_series["order-service"][i]["error_rate_5xx"] = round(min(48.0, 14.0 + step * 3.1), 2)
            metrics_series["order-service"][i]["cpu_cores"] = round(1.15 + step * 0.05, 3)

            # Downstream DB load
            metrics_series["postgres-orders"][i]["cpu_cores"] = round(1.85 + step * 0.08, 3)
            metrics_series["postgres-orders"][i]["p95_latency_ms"] = round(310.0 + step * 25.0, 2)

            # Upstream propagation: checkout-service & api-gateway
            metrics_series["checkout-service"][i]["p95_latency_ms"] = round(920.0 + step * 95.0, 2)
            metrics_series["checkout-service"][i]["error_rate_5xx"] = round(min(32.0, 8.5 + step * 2.2), 2)
            metrics_series["api-gateway"][i]["p95_latency_ms"] = round(680.0 + step * 70.0, 2)
            metrics_series["api-gateway"][i]["error_rate_5xx"] = round(min(22.0, 5.0 + step * 1.6), 2)

        for e in edges:
            if e["target_service"] in {"order-service", "postgres-orders"}:
                e["avg_latency_ms"] = 1480.0
                e["error_rate"] = 28.4

        for k in range(18):
            fault_logs.append(
                {
                    "service_name": "order-service",
                    "level": "ERROR",
                    "raw_message": f"HikariPool-1 - Connection is not available, request timed out after 3000{k % 9}ms. Active=50/50 waiting={110 + k} host=10.244.3.{12 + (k % 5)}",
                }
            )
        for k in range(8):
            fault_logs.append(
                {
                    "service_name": "order-service",
                    "level": "ERROR",
                    "raw_message": f"SQLTransientConnectionException: order_db pool exhausted while committing tx_id=a1b2c3d4-5555-4aaa-8bbb-12345678900{k}",
                }
            )
        for k in range(10):
            fault_logs.append(
                {
                    "service_name": "checkout-service",
                    "level": "ERROR",
                    "raw_message": f"Upstream call to http://order-service:8080/orders failed with HTTP 504 Gateway Timeout after 250{k}ms",
                }
            )
        for k in range(8):
            fault_logs.append(
                {
                    "service_name": "api-gateway",
                    "level": "WARN",
                    "raw_message": f"Proxy upstream checkout-service returned status=503 latency={1820 + k * 14}ms client=192.168.10.{20 + k}",
                }
            )

    elif scenario_id == "gateway_down":
        title = "API Gateway Servis Kesintisi / Süreç Çökmesi (Metrik Eksikliği)"
        severity = "critical"
        ground_truth = "api-gateway"
        for i in range(fault_start, n_points):
            step = i - fault_start + 1
            # Root cause: api-gateway crashes -> metrics drop to None & missing_ratio spikes
            if i >= fault_start + 1:
                metrics_series["api-gateway"][i]["p95_latency_ms"] = None
                metrics_series["api-gateway"][i]["error_rate_5xx"] = None
                metrics_series["api-gateway"][i]["cpu_cores"] = None
                metrics_series["api-gateway"][i]["anon_memory_mb"] = None
                metrics_series["api-gateway"][i]["db_pool_used"] = None
                metrics_series["api-gateway"][i]["request_rate"] = None
                metrics_series["api-gateway"][i]["metric_missing_ratio"] = 0.92
            else:
                metrics_series["api-gateway"][i]["error_rate_5xx"] = 62.0
                metrics_series["api-gateway"][i]["metric_missing_ratio"] = 0.45

            # Upstream edge-ingress sees massive 502/503 errors
            metrics_series["edge-ingress"][i]["error_rate_5xx"] = round(min(94.0, 58.0 + step * 3.8), 2)
            metrics_series["edge-ingress"][i]["p95_latency_ms"] = round(420.0 + step * 18.0, 2)

            # Downstream services see sudden traffic drop (victim of missing gateway)
            for ds in ("checkout-service", "auth-service", "inventory-service"):
                metrics_series[ds][i]["request_rate"] = round(max(2.0, 12.0 - step * 0.9), 2)

        for e in edges:
            if e["target_service"] == "api-gateway":
                e["error_rate"] = 89.2
                e["avg_latency_ms"] = 510.0

        for k in range(12):
            fault_logs.append(
                {
                    "service_name": "api-gateway",
                    "level": "FATAL",
                    "raw_message": f"Container api-gateway-7f9b8c-x{k} terminated with exit code 137 (SIGKILL / OOMKilled) on node ocp-worker-01",
                }
            )
        for k in range(14):
            fault_logs.append(
                {
                    "service_name": "edge-ingress",
                    "level": "ERROR",
                    "raw_message": f"connect() failed (111: Connection refused) while connecting to upstream api-gateway:8080 client=10.128.0.{30 + k} status=502",
                }
            )

    else:  # inventory_memory_leak
        title = "Inventory Servisi cgroup v2 Anon Bellek Sızıntısı ve GC Darboğazı"
        severity = "high"
        ground_truth = "inventory-service"
        for i in range(n_points):
            # Continuous cgroup v2 anon memory climb across the window, accelerating in fault window
            if i < fault_start:
                metrics_series["inventory-service"][i]["anon_memory_mb"] = round(380.0 + i * 9.5 + rng.normal(0, 3), 2)
            else:
                step = i - fault_start + 1
                metrics_series["inventory-service"][i]["anon_memory_mb"] = round(540.0 + step * 58.0 + rng.normal(0, 5), 2)
                metrics_series["inventory-service"][i]["p95_latency_ms"] = round(490.0 + step * 82.0, 2)
                metrics_series["inventory-service"][i]["cpu_cores"] = round(1.35 + step * 0.09, 3)
                metrics_series["inventory-service"][i]["error_rate_5xx"] = round(min(26.0, 4.5 + step * 2.0), 2)
                # Propagated latency to order-service and api-gateway
                metrics_series["order-service"][i]["p95_latency_ms"] = round(360.0 + step * 48.0, 2)
                metrics_series["order-service"][i]["error_rate_5xx"] = round(min(15.0, 2.2 + step * 1.1), 2)

        for e in edges:
            if e["target_service"] == "inventory-service":
                e["avg_latency_ms"] = 840.0
                e["error_rate"] = 14.5

        for k in range(15):
            fault_logs.append(
                {
                    "service_name": "inventory-service",
                    "level": "ERROR",
                    "raw_message": f"MemoryPressureWarning: cgroup v2 anon memory reached {840 + k * 24}MB (94% of limit); GC pause took {1180 + k * 45}ms cache_entries={480000 + k * 15000}",
                }
            )
        for k in range(7):
            fault_logs.append(
                {
                    "service_name": "inventory-service",
                    "level": "ERROR",
                    "raw_message": f"MemoryError: unable to allocate 64MB buffer for SKU catalog snapshot req_id=7777aaaa-1111-4222-8333-abcdef00000{k}",
                }
            )
        for k in range(8):
            fault_logs.append(
                {
                    "service_name": "order-service",
                    "level": "WARN",
                    "raw_message": f"Inventory reservation RPC timed out after 120{k}ms for sku_id={9001 + k} retrying attempt=2",
                }
            )

    # Also provide raw log text representation for Workbench editor loading
    raw_log_lines = [
        f"{timestamps[min(i, fault_start - 1)]} {l['level']} [{l['service_name']}] {l['raw_message']}"
        for i, l in enumerate(baseline_logs[:16])
    ] + [
        f"{timestamps[min(fault_start + (i % (n_points - fault_start)), n_points - 1)]} {l['level']} [{l['service_name']}] {l['raw_message']}"
        for i, l in enumerate(fault_logs)
    ]

    return {
        "scenario_id": scenario_id,
        "title": title,
        "severity": severity,
        "ground_truth_service": ground_truth,
        "services": services,
        "edges": edges,
        "metrics_series": metrics_series,
        "baseline_logs": baseline_logs,
        "fault_logs": fault_logs,
        "fault_start_idx": fault_start,
        "fault_end_idx": fault_end,
        "raw_logs_text": "\n".join(raw_log_lines),
    }


SCENARIO_CATALOG = [
    {
        "id": "order_db_pool",
        "name": "1. Order DB Pool Exhaustion + Gateway Yayılımı",
        "description": "order-service veritabanı bağlantı havuzu %99 doygunluğa ulaşır; 504/503 hataları checkout-service ve api-gateway üzerine yayılır.",
        "expected_root_cause": "order-service",
        "fault_type": "DB Pool Exhaustion",
    },
    {
        "id": "gateway_down",
        "name": "2. API Gateway Service Down / Metrik Eksikliği",
        "description": "api-gateway SIGKILL/OOMKilled ile çöker, metric_missing_ratio 0.92'ye fırlar ve edge-ingress üzerinde 502 dalgası başlar.",
        "expected_root_cause": "api-gateway",
        "fault_type": "Service Crash / Missing Metrics",
    },
    {
        "id": "inventory_memory_leak",
        "name": "3. Inventory cgroup v2 Anon Memory Leak",
        "description": "inventory-service page cache hariç anon bellekte sürekli +45 MB/dk artış gösterir, GC duraksamaları order-service gecikmesini tetikler.",
        "expected_root_cause": "inventory-service",
        "fault_type": "Anon Memory Leak",
    },
]
