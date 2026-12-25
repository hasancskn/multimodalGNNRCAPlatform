import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.api.ingest import _ensure_service_node, _persist_logs
from app.connectors.clients import pull_from_connector
from app.core.database import AsyncSessionLocal
from app.models.entities import ConnectorConfig, MetricSample, ServiceEdge

logger = logging.getLogger("nexus.worker")


async def connector_polling_loop(stop_event: asyncio.Event) -> None:
    """Background polling loop for enabled pull connectors (Prometheus, Loki, ELK, Jaeger, Grafana)."""
    while not stop_event.is_set():
        try:
            async with AsyncSessionLocal() as db:
                now = datetime.now(timezone.utc)
                conns = (
                    await db.execute(select(ConnectorConfig).where(ConnectorConfig.is_enabled.is_(True)))
                ).scalars().all()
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
                            await _ensure_service_node(db, m["service_name"])
                            db.add(MetricSample(service_name=m["service_name"], timestamp=now, p95_latency_ms=m.get("p95_latency_ms")))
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
        except Exception as exc:
            logger.debug("Connector poll iteration skipped: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            continue
