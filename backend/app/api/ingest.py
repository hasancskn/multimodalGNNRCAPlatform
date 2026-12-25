import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.notifications import dispatch_incident_notifications
from app.core.database import get_db
from app.core.otlp_decoder import parse_otlp_request
from app.core.redis_bus import get_redis_bus
from app.core.security import verify_api_key_if_strict, verify_ingest_api_key
from app.ml.anomaly_detector import analyze_service_window
from app.ml.drain_parser import get_live_drain_processor
from app.ml.pipeline import run_full_rca_pipeline
from app.models.entities import (
    ConnectorConfig,
    Incident,
    LogEntry,
    LogTemplate,
    MetricSample,
    ModelConfiguration,
    ServiceEdge,
    ServiceNode,
)
from app.schemas.dto import LogIngestBatch, MetricIngestBatch, TraceIngestBatch

router = APIRouter(tags=["ingestion"])


async def _ensure_service_node(db: AsyncSession, service_name: str, host: str = "ingested-host") -> ServiceNode:
    node = (await db.execute(select(ServiceNode).where(ServiceNode.name == service_name))).scalar_one_or_none()
    if not node:
        node = ServiceNode(
            name=service_name,
            namespace="production",
            tier="core",
            language="unknown",
            host=host or "ingested-host",
            health_status="healthy",
        )
        db.add(node)
        await db.flush()
    return node


async def _persist_logs(db: AsyncSession, items: list[dict[str, Any]]) -> int:
    drain = get_live_drain_processor()
    now = datetime.now(timezone.utc)
    count = 0
    for item in items:
        svc = str(item.get("service_name") or "unknown-service")
        msg = str(item.get("message") or item.get("raw_message") or "").strip()
        if not msg:
            continue
        lvl = str(item.get("level") or "INFO").upper()
        ts = item.get("timestamp") or now
        parsed = drain.parse_line(msg)

        await _ensure_service_node(db, svc, host=str(item.get("host") or "agent"))
        db.add(
            LogEntry(
                service_name=svc,
                timestamp=ts,
                level=lvl,
                raw_message=msg,
                template_cluster_id=parsed.cluster_id,
                template_text=parsed.template,
                trace_id=item.get("trace_id"),
                span_id=item.get("span_id"),
                host=item.get("host"),
            )
        )

        tmpl = (
            await db.execute(
                select(LogTemplate).where(
                    LogTemplate.service_name == svc,
                    LogTemplate.cluster_id == parsed.cluster_id,
                )
            )
        ).scalar_one_or_none()
        is_err = lvl in {"ERROR", "FATAL", "CRITICAL", "ERR"}
        if not tmpl:
            db.add(
                LogTemplate(
                    service_name=svc,
                    cluster_id=parsed.cluster_id,
                    template_text=parsed.template,
                    param_count=parsed.param_count,
                    total_count=1,
                    error_count=1 if is_err else 0,
                    first_seen=ts,
                    last_seen=ts,
                )
            )
        else:
            tmpl.template_text = parsed.template
            tmpl.total_count += 1
            if is_err:
                tmpl.error_count += 1
            tmpl.last_seen = ts
        count += 1
    if count > 0:
        drain.save_state()
    return count


async def trigger_incident_from_live_data(
    db: AsyncSession,
    title: str,
    severity: str = "critical",
    trigger_source: str = "anomaly_detector",
    hint_service: str | None = None,
) -> Incident:
    """Gather recent telemetry, logs, and topology from DB and execute full 2-stage RCA pipeline."""
    now = datetime.now(timezone.utc)
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    nodes = (await db.execute(select(ServiceNode))).scalars().all()
    edges_rows = (await db.execute(select(ServiceEdge))).scalars().all()

    services = [n.name for n in nodes]
    if hint_service and hint_service not in services:
        services.append(hint_service)
    edges = [
        {
            "source_service": e.source_service,
            "target_service": e.target_service,
            "call_rate": e.call_rate,
            "avg_latency_ms": e.avg_latency_ms,
            "error_rate": e.error_rate,
        }
        for e in edges_rows
    ]

    metrics_series: dict[str, list[dict[str, Any]]] = {}
    for svc in services:
        samples = (
            await db.execute(
                select(MetricSample)
                .where(MetricSample.service_name == svc)
                .order_by(desc(MetricSample.timestamp))
                .limit(24)
            )
        ).scalars().all()
        samples = list(reversed(samples))
        metrics_series[svc] = [
            {
                "timestamp": s.timestamp.strftime("%H:%M:%S"),
                "p95_latency_ms": s.p95_latency_ms,
                "error_rate_5xx": s.error_rate_5xx,
                "cpu_cores": s.cpu_cores,
                "anon_memory_mb": s.anon_memory_mb,
                "db_pool_used": s.db_pool_used,
                "request_rate": s.request_rate,
                "metric_missing_ratio": s.metric_missing_ratio,
            }
            for s in samples
        ]

    recent_logs = (
        await db.execute(select(LogEntry).order_by(desc(LogEntry.timestamp)).limit(250))
    ).scalars().all()
    recent_logs = list(reversed(recent_logs))
    split_at = max(len(recent_logs) // 2, 1)
    baseline_logs = [
        {"service_name": l.service_name, "level": l.level, "raw_message": l.raw_message}
        for l in recent_logs[:split_at]
    ]
    fault_logs = [
        {"service_name": l.service_name, "level": l.level, "raw_message": l.raw_message}
        for l in recent_logs[split_at:]
    ]

    max_len = max((len(v) for v in metrics_series.values()), default=10)
    fault_start = max(int(max_len * 0.6), 1)
    fault_end = max(max_len - 1, fault_start)

    # Check if an enabled Grafana connector exists
    graf_conn = (
        await db.execute(
            select(ConnectorConfig).where(
                ConnectorConfig.connector_type == "grafana",
                ConnectorConfig.is_enabled.is_(True),
            )
        )
    ).scalar_one_or_none()
    graf_cfg = None
    if graf_conn:
        graf_cfg = {
            "base_url": graf_conn.base_url,
            "token": graf_conn.credentials_json.get("token", ""),
            "dashboard_uid": graf_conn.query_config_json.get("dashboard_uid", ""),
        }

    vlm_cfg = None
    if cfg:
        vlm_cfg = {
            "vlm_enabled": cfg.vlm_enabled,
            "vlm_base_url": cfg.vlm_base_url,
            "vlm_model_name": cfg.vlm_model_name,
            "vlm_api_key": cfg.vlm_api_key,
            "vlm_qlora_adapter": cfg.vlm_qlora_adapter,
        }

    code = f"INC-{now.strftime('%Y')}-{uuid.uuid4().hex[:4].upper()}"
    result = await run_full_rca_pipeline(
        incident_code=code,
        services=services,
        edges=edges,
        metrics_series=metrics_series,
        baseline_logs=baseline_logs,
        fault_logs=fault_logs,
        fault_start_idx=fault_start,
        fault_end_idx=fault_end,
        feature_mode=cfg.active_feature_mode if cfg else "T+LT",
        z_threshold=cfg.z_threshold if cfg else 3.5,
        window_seconds=cfg.window_seconds if cfg else 15,
        top_k=cfg.top_k if cfg else 3,
        gat_heads=cfg.gat_heads if cfg else 4,
        gat_hidden_dim=cfg.gat_hidden_dim if cfg else 32,
        grafana_config=graf_cfg,
        vlm_config=vlm_cfg,
    )

    inc = Incident(
        code=code,
        title=title,
        severity=severity,
        status="open",
        trigger_source=trigger_source,
        detected_at=now,
        window_start=result["window_start"],
        window_end=result["window_end"],
        top_suspect_service=result["top_suspect_service"],
        feature_mode=result["feature_mode"],
        gnn_results_json=result["gnn_results"],
        template_diff_json=result["template_diff"],
        metrics_series_json=result["metrics_series"],
        topology_snapshot_json=result["topology_snapshot"],
        visual_channel=result["visual_channel"],
        visual_image_paths_json=result["visual_image_paths"],
        vlm_report_json=result["vlm_report"],
        vlm_engine_used=result["vlm_engine_used"],
    )
    db.add(inc)
    await db.commit()
    await db.refresh(inc)
    await get_redis_bus().publish_event(
        "incident_created",
        {
            "id": inc.id,
            "code": inc.code,
            "title": inc.title,
            "severity": inc.severity,
            "top_suspect_service": inc.top_suspect_service,
            "trigger_source": inc.trigger_source,
            "detected_at": inc.detected_at.isoformat(),
        },
    )
    try:
        await dispatch_incident_notifications(db, inc)
    except Exception:
        pass
    return inc


async def evaluate_stage0_and_maybe_trigger(
    db: AsyncSession,
    touched_services: set[str],
    trigger_source: str = "anomaly_detector",
) -> tuple[list[str], int | None]:
    """Shared Stage 0 evaluator backed by Redis sliding window (with DB fallback) and distributed cooldown lock."""
    now = datetime.now(timezone.utc)
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    z_thresh = cfg.z_threshold if cfg else 3.5
    bus = get_redis_bus()

    anomalous_services: list[str] = []
    for svc in touched_services:
        dicts = await bus.get_recent_window(svc, limit=20)
        if len(dicts) < 6:
            rows = (
                await db.execute(
                    select(MetricSample)
                    .where(MetricSample.service_name == svc)
                    .order_by(desc(MetricSample.timestamp))
                    .limit(20)
                )
            ).scalars().all()
            if len(rows) < 6:
                continue
            rows = list(reversed(rows))
            dicts = [
                {
                    "p95_latency_ms": r.p95_latency_ms,
                    "error_rate_5xx": r.error_rate_5xx,
                    "cpu_cores": r.cpu_cores,
                    "anon_memory_mb": r.anon_memory_mb,
                    "db_pool_used": r.db_pool_used,
                    "request_rate": r.request_rate,
                    "metric_missing_ratio": r.metric_missing_ratio,
                }
                for r in rows
            ]
        summary = analyze_service_window(svc, dicts[:-3], dicts[-3:], z_threshold=z_thresh)
        node = (await db.execute(select(ServiceNode).where(ServiceNode.name == svc))).scalar_one_or_none()
        if node:
            node.last_anomaly_score = summary.composite_z
            node.metric_missing_ratio = summary.metric_missing_ratio
            node.health_status = "critical" if summary.composite_z >= z_thresh * 2 else ("degraded" if summary.is_anomalous else "healthy")
        if summary.is_anomalous:
            anomalous_services.append(svc)
    await db.commit()

    triggered_incident_id = None
    if anomalous_services:
        lock_ok = await bus.acquire_incident_cooldown(ttl_seconds=90)
        if lock_ok:
            recent_inc = (
                await db.execute(
                    select(Incident)
                    .where(
                        Incident.trigger_source == trigger_source,
                        Incident.detected_at >= now - timedelta(seconds=90),
                    )
                    .limit(1)
                )
            ).scalar_one_or_none()
            if not recent_inc:
                inc = await trigger_incident_from_live_data(
                    db,
                    title=f"Otomatik Anomali Tespiti: {', '.join(anomalous_services[:2])}",
                    severity="critical",
                    trigger_source=trigger_source,
                    hint_service=anomalous_services[0],
                )
                triggered_incident_id = inc.id
    return anomalous_services, triggered_incident_id


@router.post("/api/v1/ingest/logs")
async def ingest_logs(
    payload: LogIngestBatch,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_ingest_api_key),
):
    items = [item.model_dump() for item in payload.logs]
    if payload.raw_text:
        for line in payload.raw_text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            m = re.match(r"^(?:\S+\s+)?(DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\s+\[([^\]]+)\]\s+(.*)$", clean, re.I)
            if m:
                items.append({"level": m.group(1).upper(), "service_name": m.group(2), "message": m.group(3)})
            else:
                items.append({"level": "INFO", "service_name": payload.default_service, "message": clean})

    ingested = await _persist_logs(db, items)
    await db.commit()
    return {"status": "accepted", "ingested_logs": ingested}


@router.post("/api/v1/ingest/metrics")
async def ingest_metrics(
    payload: MetricIngestBatch,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_ingest_api_key),
):
    now = datetime.now(timezone.utc)
    bus = get_redis_bus()

    touched_services: set[str] = set()
    for m in payload.metrics:
        node = await _ensure_service_node(db, m.service_name)
        ts = m.timestamp or now
        db.add(
            MetricSample(
                service_name=m.service_name,
                timestamp=ts,
                p95_latency_ms=m.p95_latency_ms,
                error_rate_5xx=m.error_rate_5xx,
                cpu_cores=m.cpu_cores,
                anon_memory_mb=m.anon_memory_mb,
                rss_memory_mb=m.rss_memory_mb,
                db_pool_used=m.db_pool_used,
                request_rate=m.request_rate,
                metric_missing_ratio=m.metric_missing_ratio,
                extra_json=m.extra,
            )
        )
        await bus.push_metric_sample(
            m.service_name,
            {
                "timestamp": ts.strftime("%H:%M:%S"),
                "p95_latency_ms": m.p95_latency_ms,
                "error_rate_5xx": m.error_rate_5xx,
                "cpu_cores": m.cpu_cores,
                "anon_memory_mb": m.anon_memory_mb,
                "db_pool_used": m.db_pool_used,
                "request_rate": m.request_rate,
                "metric_missing_ratio": m.metric_missing_ratio,
            },
        )
        node.metric_missing_ratio = m.metric_missing_ratio
        touched_services.add(m.service_name)

    await db.commit()

    anomalous_services, triggered_incident_id = await evaluate_stage0_and_maybe_trigger(
        db, touched_services, trigger_source="anomaly_detector"
    )

    return {
        "status": "accepted",
        "ingested_metrics": len(payload.metrics),
        "anomalous_services": anomalous_services,
        "triggered_incident_id": triggered_incident_id,
    }


@router.post("/api/v1/ingest/traces")
async def ingest_traces(
    payload: TraceIngestBatch,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_ingest_api_key),
):
    updated_edges = 0
    for sp in payload.spans:
        await _ensure_service_node(db, sp.parent_service)
        await _ensure_service_node(db, sp.child_service)
        edge = (
            await db.execute(
                select(ServiceEdge).where(
                    ServiceEdge.source_service == sp.parent_service,
                    ServiceEdge.target_service == sp.child_service,
                )
            )
        ).scalar_one_or_none()
        if not edge:
            db.add(
                ServiceEdge(
                    source_service=sp.parent_service,
                    target_service=sp.child_service,
                    call_rate=1.0,
                    avg_latency_ms=sp.duration_ms,
                    error_rate=100.0 if sp.error else 0.0,
                    source_type="trace",
                )
            )
        else:
            edge.call_rate = round(edge.call_rate + 1.0, 2)
            edge.avg_latency_ms = round(0.8 * edge.avg_latency_ms + 0.2 * sp.duration_ms, 2)
            edge.error_rate = round(0.85 * edge.error_rate + 0.15 * (100.0 if sp.error else 0.0), 2)
        updated_edges += 1
    await db.commit()
    return {"status": "accepted", "processed_spans": updated_edges}


# OTLP/HTTP Compatible Endpoints (/v1/traces, /v1/logs, /v1/metrics — Protobuf & JSON)
@router.post("/v1/traces")
async def otlp_traces(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_api_key_if_strict),
):
    body = await parse_otlp_request(request, "traces")
    span_by_id: dict[str, str] = {}
    raw_spans: list[tuple[str, str, float, bool]] = []

    for rs in body.get("resourceSpans", []):
        attrs = {a["key"]: next(iter(a.get("value", {}).values()), "") for a in rs.get("resource", {}).get("attributes", [])}
        svc = str(attrs.get("service.name") or "otlp-service")
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                sid = sp.get("spanId", "")
                pid = sp.get("parentSpanId", "")
                if sid:
                    span_by_id[sid] = svc
                dur_ms = max(0.0, (int(sp.get("endTimeUnixNano", 0)) - int(sp.get("startTimeUnixNano", 0))) / 1e6)
                is_err = sp.get("status", {}).get("code") == 2
                raw_spans.append((pid, svc, dur_ms, is_err))

    edges_added = 0
    for pid, child_svc, dur_ms, is_err in raw_spans:
        await _ensure_service_node(db, child_svc)
        parent_svc = span_by_id.get(pid)
        if parent_svc and parent_svc != child_svc:
            edge = (
                await db.execute(
                    select(ServiceEdge).where(
                        ServiceEdge.source_service == parent_svc,
                        ServiceEdge.target_service == child_svc,
                    )
                )
            ).scalar_one_or_none()
            if not edge:
                db.add(
                    ServiceEdge(
                        source_service=parent_svc,
                        target_service=child_svc,
                        call_rate=1.0,
                        avg_latency_ms=dur_ms or 10.0,
                        error_rate=100.0 if is_err else 0.0,
                        source_type="trace",
                    )
                )
            edges_added += 1
    await db.commit()
    return {"partialSuccess": {}, "acceptedSpans": len(raw_spans), "edgesDiscovered": edges_added}


@router.post("/v1/logs")
async def otlp_logs(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_api_key_if_strict),
):
    body = await parse_otlp_request(request, "logs")
    items: list[dict[str, Any]] = []
    for rl in body.get("resourceLogs", []):
        attrs = {a["key"]: next(iter(a.get("value", {}).values()), "") for a in rl.get("resource", {}).get("attributes", [])}
        svc = str(attrs.get("service.name") or "otlp-service")
        for sl in rl.get("scopeLogs", []):
            for rec in sl.get("logRecords", []):
                msg = rec.get("body", {}).get("stringValue") or str(rec.get("body", ""))
                lvl = str(rec.get("severityText") or "INFO").upper()
                items.append({"service_name": svc, "level": lvl, "message": msg})
    ingested = await _persist_logs(db, items)
    await db.commit()
    return {"partialSuccess": {}, "acceptedLogs": ingested}


@router.post("/v1/metrics")
async def otlp_metrics(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_api_key_if_strict),
):
    body = await parse_otlp_request(request, "metrics")
    now = datetime.now(timezone.utc)
    count = 0
    for rm in body.get("resourceMetrics", []):
        attrs = {a["key"]: next(iter(a.get("value", {}).values()), "") for a in rm.get("resource", {}).get("attributes", [])}
        svc = str(attrs.get("service.name") or "otlp-service")
        await _ensure_service_node(db, svc)
        sample_kwargs: dict[str, Any] = {"service_name": svc, "timestamp": now}
        for sm in rm.get("scopeMetrics", []):
            for metric in sm.get("metrics", []):
                mname = metric.get("name", "").lower()
                pts = metric.get("gauge", {}).get("dataPoints") or metric.get("sum", {}).get("dataPoints") or []
                if not pts:
                    continue
                val = pts[-1].get("asDouble")
                if val is None:
                    val = pts[-1].get("asInt")
                if val is None:
                    continue
                fval = float(val)
                if "latency" in mname:
                    sample_kwargs["p95_latency_ms"] = fval
                elif "error" in mname:
                    sample_kwargs["error_rate_5xx"] = fval
                elif "cpu" in mname:
                    sample_kwargs["cpu_cores"] = fval
                elif "anon" in mname or "memory" in mname:
                    sample_kwargs["anon_memory_mb"] = fval
                elif "pool" in mname:
                    sample_kwargs["db_pool_used"] = fval
        db.add(MetricSample(**sample_kwargs))
        count += 1
    await db.commit()
    return {"partialSuccess": {}, "acceptedMetrics": count}


@router.post("/api/v1/webhooks/alertmanager")
async def alertmanager_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    _=Depends(verify_api_key_if_strict),
):
    """Prometheus / Grafana / OpenShift Alertmanager webhook receiver -> auto-starts full RCA incident."""
    payload = await request.json()
    alerts = payload.get("alerts", [])
    firing = [a for a in alerts if a.get("status", "firing") == "firing"] or alerts

    first = firing[0] if firing else {}
    labels = first.get("labels", {})
    annotations = first.get("annotations", {})
    alert_name = labels.get("alertname") or "Alertmanager Alarmı"
    svc = labels.get("service") or labels.get("app") or labels.get("pod")
    sev = str(labels.get("severity") or "critical").lower()
    if sev not in {"critical", "high", "medium", "low"}:
        sev = "critical"
    summary = annotations.get("summary") or annotations.get("description") or alert_name

    inc = await trigger_incident_from_live_data(
        db=db,
        title=f"[Alertmanager] {alert_name}: {summary[:140]}",
        severity=sev,
        trigger_source="alertmanager",
        hint_service=svc,
    )
    return {
        "status": "incident_created",
        "incident_id": inc.id,
        "incident_code": inc.code,
        "top_suspect_service": inc.top_suspect_service,
    }
