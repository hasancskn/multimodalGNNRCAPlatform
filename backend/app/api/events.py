import asyncio
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.redis_bus import get_redis_bus
from app.ml.gnn_engine import get_gnn_engine
from app.models.entities import Incident, LogTemplate, ServiceNode

router = APIRouter(prefix="/api/v1", tags=["events-and-observability"])


@router.get("/events/stream")
async def stream_live_events(request: Request):
    """Real-time Server-Sent Events (SSE) stream backed by Redis Pub/Sub."""
    bus = get_redis_bus()

    async def event_generator():
        connected_evt = {
            "type": "connected",
            "payload": {"timestamp": datetime.now(timezone.utc).isoformat()},
        }
        yield f"event: connected\ndata: {json.dumps(connected_evt['payload'])}\n\n"

        redis_ok = await bus.ping()
        if not redis_ok:
            # Graceful heartbeat loop if Redis is offline
            while not await request.is_disconnected():
                yield ": heartbeat\n\n"
                await asyncio.sleep(15)
            return

        queue: asyncio.Queue[dict] = asyncio.Queue()

        async def _reader():
            try:
                async for evt in bus.subscribe_events():
                    await queue.put(evt)
            except asyncio.CancelledError:
                return
            except Exception:
                return

        reader_task = asyncio.create_task(_reader())
        try:
            while not await request.is_disconnected():
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=20.0)
                    evt_type = str(evt.get("type") or "message")
                    payload = evt.get("payload") or {}
                    yield f"event: {evt_type}\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            reader_task.cancel()
            try:
                await reader_task
            except asyncio.CancelledError:
                pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/metrics/prometheus", response_class=PlainTextResponse)
async def prometheus_self_metrics(db: AsyncSession = Depends(get_db)):
    """Self-observability endpoint exposing Nexus RCA platform health in Prometheus format."""
    total_incidents = (await db.execute(select(func.count(Incident.id)))).scalar_one()
    active_incidents = (
        await db.execute(select(func.count(Incident.id)).where(Incident.status != "resolved"))
    ).scalar_one()
    monitored_services = (await db.execute(select(func.count(ServiceNode.id)))).scalar_one()
    degraded_services = (
        await db.execute(select(func.count(ServiceNode.id)).where(ServiceNode.health_status != "healthy"))
    ).scalar_one()
    drain_templates = (await db.execute(select(func.count(LogTemplate.id)))).scalar_one()
    redis_up = 1 if await get_redis_bus().ping() else 0
    gnn_trained = 1 if get_gnn_engine().is_trained else 0

    lines = [
        "# HELP nexus_incidents_total Total RCA incidents recorded.",
        "# TYPE nexus_incidents_total counter",
        f"nexus_incidents_total {total_incidents}",
        "# HELP nexus_incidents_active Currently open or investigating RCA incidents.",
        "# TYPE nexus_incidents_active gauge",
        f"nexus_incidents_active {active_incidents}",
        "# HELP nexus_monitored_services Total discovered microservices in topology.",
        "# TYPE nexus_monitored_services gauge",
        f"nexus_monitored_services {monitored_services}",
        "# HELP nexus_degraded_services Services currently degraded or critical.",
        "# TYPE nexus_degraded_services gauge",
        f"nexus_degraded_services {degraded_services}",
        "# HELP nexus_drain_templates_total Total Drain3 log templates mined.",
        "# TYPE nexus_drain_templates_total gauge",
        f"nexus_drain_templates_total {drain_templates}",
        "# HELP nexus_gnn_checkpoint_trained Whether a Human-in-the-Loop GAT+GCN checkpoint is active (1=yes, 0=no).",
        "# TYPE nexus_gnn_checkpoint_trained gauge",
        f"nexus_gnn_checkpoint_trained {gnn_trained}",
        "# HELP nexus_redis_connected Whether Redis event bus is reachable (1=up, 0=down).",
        "# TYPE nexus_redis_connected gauge",
        f"nexus_redis_connected {redis_up}",
        "",
    ]
    return PlainTextResponse("\n".join(lines), media_type="text/plain; version=0.0.4")
