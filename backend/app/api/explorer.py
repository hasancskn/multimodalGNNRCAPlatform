from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.entities import LogEntry, LogTemplate, ServiceEdge, ServiceNode
from app.schemas.dto import EdgeUpsertRequest, NodeUpsertRequest

router = APIRouter(prefix="/api/v1/explorer", tags=["explorer"])


@router.get("/topology")
async def get_topology(db: AsyncSession = Depends(get_db)):
    nodes = (await db.execute(select(ServiceNode).order_by(ServiceNode.name))).scalars().all()
    edges = (await db.execute(select(ServiceEdge).order_by(ServiceEdge.id))).scalars().all()
    return {
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "namespace": n.namespace,
                "tier": n.tier,
                "language": n.language,
                "host": n.host,
                "health_status": n.health_status,
                "last_anomaly_score": n.last_anomaly_score,
                "metric_missing_ratio": n.metric_missing_ratio,
            }
            for n in nodes
        ],
        "edges": [
            {
                "id": e.id,
                "source": e.source_service,
                "target": e.target_service,
                "call_rate": e.call_rate,
                "avg_latency_ms": e.avg_latency_ms,
                "error_rate": e.error_rate,
                "source_type": e.source_type,
            }
            for e in edges
        ],
    }


@router.post("/topology/nodes", status_code=201)
async def upsert_node(payload: NodeUpsertRequest, db: AsyncSession = Depends(get_db)):
    node = (await db.execute(select(ServiceNode).where(ServiceNode.name == payload.name.strip()))).scalar_one_or_none()
    if node:
        node.namespace = payload.namespace
        node.tier = payload.tier
        node.language = payload.language
        node.host = payload.host
    else:
        node = ServiceNode(
            name=payload.name.strip(),
            namespace=payload.namespace,
            tier=payload.tier,
            language=payload.language,
            host=payload.host,
            health_status="healthy",
        )
        db.add(node)
    await db.commit()
    await db.refresh(node)
    return {"id": node.id, "name": node.name}


@router.post("/topology/edges", status_code=201)
async def upsert_edge(payload: EdgeUpsertRequest, db: AsyncSession = Depends(get_db)):
    for svc in (payload.source_service.strip(), payload.target_service.strip()):
        exists = (await db.execute(select(ServiceNode).where(ServiceNode.name == svc))).scalar_one_or_none()
        if not exists:
            db.add(ServiceNode(name=svc, namespace="production", tier="core", language="unknown", host="manual"))

    edge = (
        await db.execute(
            select(ServiceEdge).where(
                ServiceEdge.source_service == payload.source_service.strip(),
                ServiceEdge.target_service == payload.target_service.strip(),
            )
        )
    ).scalar_one_or_none()
    if edge:
        edge.call_rate = payload.call_rate
        edge.avg_latency_ms = payload.avg_latency_ms
        edge.error_rate = payload.error_rate
        edge.source_type = payload.source_type
    else:
        edge = ServiceEdge(
            source_service=payload.source_service.strip(),
            target_service=payload.target_service.strip(),
            call_rate=payload.call_rate,
            avg_latency_ms=payload.avg_latency_ms,
            error_rate=payload.error_rate,
            source_type=payload.source_type,
        )
        db.add(edge)
    await db.commit()
    await db.refresh(edge)
    return {"id": edge.id, "source": edge.source_service, "target": edge.target_service}


@router.delete("/topology/edges/{edge_id}")
async def delete_edge(edge_id: int, db: AsyncSession = Depends(get_db)):
    edge = (await db.execute(select(ServiceEdge).where(ServiceEdge.id == edge_id))).scalar_one_or_none()
    if not edge:
        raise HTTPException(status_code=404, detail="Bağımlılık kenarı bulunamadı.")
    await db.delete(edge)
    await db.commit()
    return {"status": "deleted", "id": edge_id}


@router.get("/templates")
async def list_templates(service: Optional[str] = None, q: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    stmt = select(LogTemplate).order_by(desc(LogTemplate.total_count))
    if service:
        stmt = stmt.where(LogTemplate.service_name == service)
    rows = (await db.execute(stmt.limit(150))).scalars().all()
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r.template_text.lower() or ql in r.service_name.lower()]
    return [
        {
            "id": r.id,
            "service_name": r.service_name,
            "cluster_id": r.cluster_id,
            "template_text": r.template_text,
            "param_count": r.param_count,
            "total_count": r.total_count,
            "error_count": r.error_count,
            "first_seen": r.first_seen.isoformat(),
            "last_seen": r.last_seen.isoformat(),
        }
        for r in rows
    ]


@router.get("/logs")
async def search_logs(
    service: Optional[str] = None,
    level: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 120,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(LogEntry).order_by(desc(LogEntry.timestamp))
    if service:
        stmt = stmt.where(LogEntry.service_name == service)
    if level:
        stmt = stmt.where(LogEntry.level == level.upper())
    rows = (await db.execute(stmt.limit(min(limit, 300)))).scalars().all()
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r.raw_message.lower() or ql in (r.template_text or "").lower()]
    return [
        {
            "id": r.id,
            "service_name": r.service_name,
            "timestamp": r.timestamp.isoformat(),
            "level": r.level,
            "raw_message": r.raw_message,
            "template_cluster_id": r.template_cluster_id,
            "template_text": r.template_text,
            "host": r.host,
        }
        for r in rows
    ]
