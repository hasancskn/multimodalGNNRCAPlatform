#!/usr/bin/env python3
"""
Nexus RCA Demo Sandbox — Live Microservice Telemetry & Chaos Fault Simulator.
Continuously emits 15s metrics, Drain3-ready logs, and trace spans to the Ingestion API,
periodically injecting DB Pool Exhaustion, Service Crash (missing metrics), or Anon Memory Leak faults.
"""
import json
import os
import random
import time
import urllib.request

API_URL = os.getenv("NEXUS_API_URL", "http://backend:8000").rstrip("/")
API_KEY = os.getenv("NEXUS_API_KEY", "nxrca_live_demo_ingest_key_2026")
EMIT_INTERVAL = int(os.getenv("EMIT_INTERVAL_SECONDS", "15"))
FAULT_CYCLE = int(os.getenv("FAULT_CYCLE_INTERVAL", "120"))

SERVICES = [
    "edge-ingress",
    "api-gateway",
    "auth-service",
    "checkout-service",
    "order-service",
    "inventory-service",
    "payment-service",
    "postgres-orders",
]


def post_json(path: str, payload: dict) -> None:
    req = urllib.request.Request(
        f"{API_URL}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()


def main() -> None:
    print(f"[demo-sandbox] Streaming live telemetry to {API_URL} every {EMIT_INTERVAL}s...")
    tick = 0
    while True:
        tick += 1
        cycle_pos = (tick * EMIT_INTERVAL) % FAULT_CYCLE
        in_fault = cycle_pos >= (FAULT_CYCLE - 45)
        fault_kind = (tick // max(FAULT_CYCLE // EMIT_INTERVAL, 1)) % 3

        metrics = []
        logs = []
        for svc in SERVICES:
            lat = 26.0 + random.uniform(-3, 4)
            err = 0.15 + random.uniform(0, 0.1)
            cpu = 0.42 + random.uniform(-0.05, 0.06)
            anon = 310.0 + random.uniform(-6, 8)
            db_pool = 28.0 + random.uniform(-3, 4)
            req_rate = 180.0 + random.uniform(-12, 12)
            missing = 0.0

            if in_fault and fault_kind == 0 and svc == "order-service":
                db_pool = 98.5
                lat = 2150.0 + random.uniform(-80, 140)
                err = 34.0
                logs.append({
                    "service_name": svc,
                    "level": "ERROR",
                    "message": f"HikariPool-1 - Connection is not available, request timed out after {random.randint(30000, 30500)}ms active=50/50",
                })
            elif in_fault and fault_kind == 1 and svc == "api-gateway":
                lat = err = cpu = anon = db_pool = req_rate = None
                missing = 0.92
                logs.append({
                    "service_name": svc,
                    "level": "FATAL",
                    "message": f"Container api-gateway exited with code 137 (SIGKILL / OOMKilled) tick={tick}",
                })
            elif in_fault and fault_kind == 2 and svc == "inventory-service":
                anon = 760.0 + (cycle_pos * 4.5)
                lat = 820.0 + random.uniform(0, 120)
                err = 14.5
                logs.append({
                    "service_name": svc,
                    "level": "ERROR",
                    "message": f"MemoryPressureWarning: cgroup v2 anon memory reached {int(anon)}MB; GC pause 1420ms",
                })
            else:
                logs.append({
                    "service_name": svc,
                    "level": "INFO",
                    "message": f"Handled request id={random.randint(10000, 99999)} in {int(lat or 25)}ms status=200",
                })

            metrics.append({
                "service_name": svc,
                "p95_latency_ms": round(lat, 2) if lat is not None else None,
                "error_rate_5xx": round(err, 2) if err is not None else None,
                "cpu_cores": round(cpu, 3) if cpu is not None else None,
                "anon_memory_mb": round(anon, 2) if anon is not None else None,
                "db_pool_used": round(db_pool, 2) if db_pool is not None else None,
                "request_rate": round(req_rate, 2) if req_rate is not None else None,
                "metric_missing_ratio": missing,
            })

        try:
            post_json("/api/v1/ingest/metrics", {"metrics": metrics})
            post_json("/api/v1/ingest/logs", {"logs": logs})
        except Exception as exc:
            print(f"[demo-sandbox] Emit error: {exc}")

        time.sleep(EMIT_INTERVAL)


if __name__ == "__main__":
    main()
