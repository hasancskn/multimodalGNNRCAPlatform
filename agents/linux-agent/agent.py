#!/usr/bin/env python3
"""
Nexus RCA Lightweight Linux Telemetry & Log Collector.
Reads /proc/stat, /proc/meminfo, cgroup v2 memory.stat (specifically `anon` excluding page cache),
and tailed log files / journald, shipping batches to Nexus RCA Ingestion API.
"""
import os
import socket
import time
import urllib.request
import json
from pathlib import Path

API_URL = os.getenv("NEXUS_API_URL", "http://localhost:8080").rstrip("/")
API_KEY = os.getenv("NEXUS_API_KEY", "nxrca_live_demo_ingest_key_2026")
SERVICE_NAME = os.getenv("SERVICE_NAME", socket.gethostname())
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL_SECONDS", "15"))
PROC_ROOT = Path(os.getenv("HOST_PROC", "/host/proc" if Path("/host/proc").exists() else "/proc"))
CGROUP_ROOT = Path(os.getenv("HOST_CGROUP", "/host/cgroup" if Path("/host/cgroup").exists() else "/sys/fs/cgroup"))
LOG_PATHS = [p.strip() for p in os.getenv("LOG_PATHS", "/var/log/syslog,/var/log/messages").split(",") if p.strip()]

_prev_cpu = None
_file_offsets: dict[str, int] = {}


def read_cpu_cores() -> float:
    global _prev_cpu
    stat_path = PROC_ROOT / "stat"
    if not stat_path.exists():
        return 0.0
    parts = stat_path.read_text().splitlines()[0].split()[1:]
    nums = [int(x) for x in parts[:8]]
    idle = nums[3] + nums[4]
    total = sum(nums)
    if _prev_cpu is None:
        _prev_cpu = (idle, total)
        return 0.25
    d_idle = idle - _prev_cpu[0]
    d_total = max(total - _prev_cpu[1], 1)
    _prev_cpu = (idle, total)
    ncpu = os.cpu_count() or 1
    busy_ratio = max(0.0, 1.0 - (d_idle / d_total))
    return round(busy_ratio * ncpu, 3)


def read_cgroup_v2_anon_mb() -> tuple[float, float]:
    """Read cgroup v2 memory.stat `anon` (MB, excluding page cache) and RSS fallback."""
    anon_bytes = None
    mem_stat = CGROUP_ROOT / "memory.stat"
    if mem_stat.exists():
        try:
            for line in mem_stat.read_text().splitlines():
                if line.startswith("anon "):
                    anon_bytes = int(line.split()[1])
                    break
        except Exception:
            pass

    rss_mb = 0.0
    meminfo = PROC_ROOT / "meminfo"
    if meminfo.exists():
        vals = {}
        for line in meminfo.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2:
                vals[parts[0].rstrip(":")] = int(parts[1])
        total_kb = vals.get("MemTotal", 0)
        avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
        rss_mb = round(max(0, total_kb - avail_kb) / 1024.0, 2)
        if anon_bytes is None and "AnonPages" in vals:
            anon_bytes = vals["AnonPages"] * 1024

    anon_mb = round((anon_bytes or 0) / (1024.0 * 1024.0), 2)
    return anon_mb, rss_mb


def tail_log_lines(max_per_file: int = 80) -> list[dict]:
    batch = []
    host = socket.gethostname()
    for path_str in LOG_PATHS:
        p = Path(path_str)
        if not p.exists() or not p.is_file():
            continue
        try:
            size = p.stat().st_size
            offset = _file_offsets.get(path_str, max(0, size - 8192))
            if size < offset:
                offset = 0
            with p.open("r", encoding="utf-8", errors="ignore") as f:
                f.seek(offset)
                lines = f.readlines()[-max_per_file:]
                _file_offsets[path_str] = f.tell()
            for line in lines:
                clean = line.strip()
                if not clean:
                    continue
                low = clean.lower()
                lvl = "ERROR" if any(k in low for k in ("error", "fail", "oom", "panic", "crit")) else ("WARN" if "warn" in low else "INFO")
                batch.append({"service_name": SERVICE_NAME, "level": lvl, "message": clean, "host": host})
        except Exception:
            continue
    return batch


def post_json(endpoint: str, payload: dict) -> None:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{API_URL}{endpoint}",
        data=data,
        headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()


def main() -> None:
    print(f"[nexus-linux-agent] Starting collector for service={SERVICE_NAME} -> {API_URL} (interval={POLL_INTERVAL}s)")
    while True:
        try:
            cpu = read_cpu_cores()
            anon_mb, rss_mb = read_cgroup_v2_anon_mb()
            post_json(
                "/api/v1/ingest/metrics",
                {
                    "metrics": [
                        {
                            "service_name": SERVICE_NAME,
                            "cpu_cores": cpu,
                            "anon_memory_mb": anon_mb,
                            "rss_memory_mb": rss_mb,
                            "metric_missing_ratio": 0.0,
                        }
                    ]
                },
            )
            logs = tail_log_lines()
            if logs:
                post_json("/api/v1/ingest/logs", {"logs": logs})
        except Exception as exc:
            print(f"[nexus-linux-agent] Push warning: {exc}")
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    main()
