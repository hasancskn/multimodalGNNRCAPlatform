import base64
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.crypto import decrypt_credentials_dict, validate_outbound_url


def _build_headers(auth_type: str, creds: dict[str, Any]) -> dict[str, str]:
    plain = decrypt_credentials_dict(creds)
    headers: dict[str, str] = {"Accept": "application/json"}
    if auth_type == "bearer" and plain.get("token"):
        headers["Authorization"] = f"Bearer {plain['token']}"
    elif auth_type == "api_key" and plain.get("api_key"):
        headers["Authorization"] = f"ApiKey {plain['api_key']}"
    elif auth_type == "basic" and plain.get("username"):
        raw = f"{plain.get('username', '')}:{plain.get('password', '')}".encode("utf-8")
        headers["Authorization"] = f"Basic {base64.b64encode(raw).decode('ascii')}"
    return headers


async def test_connector(
    connector_type: str,
    base_url: str,
    auth_type: str,
    creds: dict[str, Any],
) -> tuple[bool, str]:
    ok_url, reason = validate_outbound_url(base_url)
    if not ok_url:
        return False, reason
    settings = get_settings()
    base = base_url.rstrip("/")
    headers = _build_headers(auth_type, creds)
    endpoints = {
        "prometheus": f"{base}/api/v1/status/runtimeinfo",
        "grafana": f"{base}/api/health",
        "elk": f"{base}/_cluster/health",
        "loki": f"{base}/ready",
        "jaeger": f"{base}/api/services",
    }
    url = endpoints.get(connector_type, base)
    try:
        async with httpx.AsyncClient(timeout=8.0, verify=settings.outbound_tls_verify) as client:
            resp = await client.get(url, headers=headers)
            if 200 <= resp.status_code < 300:
                return True, f"Bağlantı başarılı (HTTP {resp.status_code}) — {url}"
            return False, f"Hedef servis HTTP {resp.status_code} döndürdü: {resp.text[:180]}"
    except Exception as exc:
        return False, f"Bağlantı hatası ({type(exc).__name__}): {str(exc)[:180]}"


async def pull_from_connector(
    connector_type: str,
    base_url: str,
    auth_type: str,
    creds: dict[str, Any],
    query_config: dict[str, Any],
) -> dict[str, Any]:
    """Pull metrics, logs, or trace dependency edges from an external monitoring system."""
    ok_url, reason = validate_outbound_url(base_url)
    if not ok_url:
        return {"ok": False, "metrics": [], "logs": [], "edges": [], "summary": reason}
    settings = get_settings()
    base = base_url.rstrip("/")
    headers = _build_headers(auth_type, creds)
    pulled = {"metrics": [], "logs": [], "edges": [], "summary": ""}

    try:
        async with httpx.AsyncClient(timeout=15.0, verify=settings.outbound_tls_verify) as client:
            if connector_type == "prometheus":
                # Execute all configured golden-signal & cgroup v2 PromQL queries and merge per service
                query_map = [
                    ("p95_latency_ms", query_config.get("p95_query") or "up"),
                    ("error_rate_5xx", query_config.get("error_query")),
                    ("cpu_cores", query_config.get("cpu_query")),
                    ("anon_memory_mb", query_config.get("anon_mem_query")),
                    ("db_pool_used", query_config.get("db_pool_query")),
                    ("request_rate", query_config.get("request_rate_query")),
                ]
                merged_by_svc: dict[str, dict[str, Any]] = {}
                for field_name, promql in query_map:
                    if not promql:
                        continue
                    try:
                        resp = await client.get(f"{base}/api/v1/query", params={"query": promql}, headers=headers)
                        resp.raise_for_status()
                        results = resp.json().get("data", {}).get("result", [])
                        for item in results:
                            metric_labels = item.get("metric", {})
                            svc = (
                                metric_labels.get("service")
                                or metric_labels.get("app")
                                or metric_labels.get("container")
                                or metric_labels.get("job")
                                or "prometheus-target"
                            )
                            raw_val = item["value"][1] if item.get("value") else None
                            if raw_val is None or raw_val in {"NaN", "+Inf", "-Inf"}:
                                continue
                            val = float(raw_val)
                            rec = merged_by_svc.setdefault(svc, {"service_name": svc})
                            rec[field_name] = round(val, 4)
                    except Exception:
                        continue
                pulled["metrics"] = list(merged_by_svc.values())
                pulled["summary"] = f"Prometheus'tan {len(pulled['metrics'])} servis için çoklu metrik çekildi."

            elif connector_type == "loki":
                logql = query_config.get("logql") or '{job=~".+"}'
                now_ns = int(datetime.now(timezone.utc).timestamp() * 1e9)
                start_ns = int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp() * 1e9)
                resp = await client.get(
                    f"{base}/loki/api/v1/query_range",
                    params={"query": logql, "start": start_ns, "end": now_ns, "limit": 100},
                    headers=headers,
                )
                resp.raise_for_status()
                streams = resp.json().get("data", {}).get("result", [])
                for st in streams:
                    lbl = st.get("stream", {})
                    svc = lbl.get("service") or lbl.get("app") or lbl.get("job") or "loki-service"
                    for _, line in st.get("values", []):
                        pulled["logs"].append({"service_name": svc, "level": "ERROR" if "error" in line.lower() else "INFO", "raw_message": line})
                pulled["summary"] = f"Loki'den {len(pulled['logs'])} log kaydı çekildi."

            elif connector_type == "elk":
                idx = query_config.get("index_pattern") or "logs-*"
                size = int(query_config.get("size", 100))
                body = {"size": size, "sort": [{"@timestamp": {"order": "desc"}}]}
                resp = await client.post(f"{base}/{idx}/_search", json=body, headers=headers)
                resp.raise_for_status()
                hits = resp.json().get("hits", {}).get("hits", [])
                for h in hits:
                    src = h.get("_source", {})
                    svc = src.get("service.name") or src.get("service") or src.get("kubernetes", {}).get("container", {}).get("name") or "elk-service"
                    msg = src.get("message") or str(src)[:300]
                    lvl = str(src.get("log.level") or src.get("level") or "INFO").upper()
                    pulled["logs"].append({"service_name": svc, "level": lvl, "raw_message": msg})
                pulled["summary"] = f"ELK/OpenSearch'ten {len(pulled['logs'])} log çekildi."

            elif connector_type == "jaeger":
                end_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
                lookback_ms = int(query_config.get("lookback_minutes", 15)) * 60 * 1000
                resp = await client.get(
                    f"{base}/api/dependencies",
                    params={"endTs": end_ms, "lookback": lookback_ms},
                    headers=headers,
                )
                resp.raise_for_status()
                deps = resp.json().get("data", [])
                for d in deps:
                    pulled["edges"].append(
                        {
                            "source_service": d.get("parent", "unknown"),
                            "target_service": d.get("child", "unknown"),
                            "call_rate": float(d.get("callCount", 1)),
                        }
                    )
                pulled["summary"] = f"Jaeger'dan {len(pulled['edges'])} servis bağımlılık kenarı çekildi."

            elif connector_type == "grafana":
                uid = query_config.get("dashboard_uid")
                if uid:
                    resp = await client.get(f"{base}/api/dashboards/uid/{uid}", headers=headers)
                    resp.raise_for_status()
                    title = resp.json().get("dashboard", {}).get("title", uid)
                    pulled["summary"] = f"Grafana panosu doğrulandı: '{title}' (UID: {uid})."
                else:
                    pulled["summary"] = "Grafana bağlantısı doğrulandı."

        return {"ok": True, **pulled}
    except Exception as exc:
        return {"ok": False, **pulled, "summary": f"Veri çekme başarısız: {str(exc)[:220]}"}
