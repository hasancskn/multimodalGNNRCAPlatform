import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.api.ingest import _ensure_service_node, _persist_logs, evaluate_stage0_and_maybe_trigger
from app.connectors.clients import pull_from_connector
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.redis_bus import get_redis_bus
from app.models.entities import ConnectorConfig, LogEntry, MetricSample, ServiceEdge

logger = logging.getLogger("nexus.worker")


async def connector_polling_loop(stop_event: asyncio.Event) -> None:
    """
    Background worker loop:
      1. Polls enabled pull connectors (Prometheus, Loki, ELK, Jaeger, Grafana)
      2. Pushes pulled multi-metric samples into Redis sliding window & triggers Stage 0 anomaly detection
      3. Runs periodic retention cleanup for metric_samples and log_entries
    """
    settings = get_settings()
    bus = get_redis_bus()
    last_retention_run = datetime.now(timezone.utc) - timedelta(hours=12)

    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                now = datetime.now(timezone.utc)
                conns = (
                    await db.execute(select(ConnectorConfig).where(ConnectorConfig.is_enabled.is_(True)))
                ).scalars().all()

                touched_services: set[str] = set()
                for c in conns:
                    if c.last_pulled_at and (now - c.last_pulled_at) < timedelta(seconds=c.poll_interval_seconds):
                        continue
                    res = await pull_from_connector(
                        c.connector_type,
                        c.base_url,
                        c.auth_type,
                        c.credentials_json or {},
                        c.query_config_json or {},
                    )
                    if res["ok"]:
                        c.last_pulled_at = now
                        for m in res["metrics"]:
                            svc = m["service_name"]
                            await _ensure_service_node(db, svc)
                            db.add(
                                MetricSample(
                                    service_name=svc,
                                    timestamp=now,
                                    p95_latency_ms=m.get("p95_latency_ms"),
                                    error_rate_5xx=m.get("error_rate_5xx"),
                                    cpu_cores=m.get("cpu_cores"),
                                    anon_memory_mb=m.get("anon_memory_mb"),
                                    db_pool_used=m.get("db_pool_used"),
                                    request_rate=m.get("request_rate"),
                                    metric_missing_ratio=m.get("metric_missing_ratio", 0.0),
                                )
                            )
                            await bus.push_metric_sample(
                                svc,
                                {
                                    "timestamp": now.strftime("%H:%M:%S"),
                                    "p95_latency_ms": m.get("p95_latency_ms"),
                                    "error_rate_5xx": m.get("error_rate_5xx"),
                                    "cpu_cores": m.get("cpu_cores"),
                                    "anon_memory_mb": m.get("anon_memory_mb"),
                                    "db_pool_used": m.get("db_pool_used"),
                                    "request_rate": m.get("request_rate"),
                                    "metric_missing_ratio": m.get("metric_missing_ratio", 0.0),
                                },
                            )
                            touched_services.add(svc)

                        if res["logs"]:
                            await _persist_logs(db, res["logs"])

                        for e in res["edges"]:
                            await _ensure_service_node(db, e["source_service"])
                            await _ensure_service_node(db, e["target_service"])
                            exists = (
                                await db.execute(
                                    select(ServiceEdge).where(
                                        ServiceEdge.source_service == e["source_service"],
                                        ServiceEdge.target_service == e["target_service"],
                                    )
                                )
                            ).scalar_one_or_none()
                            if not exists:
                                db.add(
                                    ServiceEdge(
                                        source_service=e["source_service"],
                                        target_service=e["target_service"],
                                        call_rate=e.get("call_rate", 1.0),
                                        source_type="trace",
                                    )
                                )
                        await db.commit()

                if touched_services:
                    await evaluate_stage0_and_maybe_trigger(db, touched_services, trigger_source="connector_pull")

                # Periodic data retention sweep (every 6 hours)
                if (now - last_retention_run) >= timedelta(hours=6):
                    cutoff = now - timedelta(days=max(settings.retention_days, 1))
                    await db.execute(delete(MetricSample).where(MetricSample.timestamp < cutoff))
                    await db.execute(delete(LogEntry).where(LogEntry.timestamp < cutoff))
                    await db.commit()
                    last_retention_run = now
        except Exception as exc:
            logger.debug("Connector poll iteration skipped: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            continue
