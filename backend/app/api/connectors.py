from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.ingest import _ensure_service_node, _persist_logs
from app.connectors.clients import pull_from_connector, test_connector
from app.core.config import get_settings
from app.core.crypto import encrypt_credentials_dict, validate_outbound_url
from app.core.database import get_db
from app.core.security import require_role_if_strict
from app.models.entities import ConnectorConfig, MetricSample, ServiceEdge, User
from app.schemas.dto import ConnectorCreateRequest, ConnectorUpdateRequest

router = APIRouter(prefix="/api/v1", tags=["connectors"])


def _serialize_connector(c: ConnectorConfig) -> dict:
    # Mask sensitive credentials in GET responses
    masked_creds = {}
    for k, v in (c.credentials_json or {}).items():
        if v:
            masked_creds[k] = "••••••••" if k in {"token", "password", "api_key"} else v
    return {
        "id": c.id,
        "name": c.name,
        "connector_type": c.connector_type,
        "base_url": c.base_url,
        "auth_type": c.auth_type,
        "credentials_masked": masked_creds,
        "query_config": c.query_config_json,
        "is_enabled": c.is_enabled,
        "poll_interval_seconds": c.poll_interval_seconds,
        "last_tested_at": c.last_tested_at.isoformat() if c.last_tested_at else None,
        "last_test_status": c.last_test_status,
        "last_test_message": c.last_test_message,
        "last_pulled_at": c.last_pulled_at.isoformat() if c.last_pulled_at else None,
    }


@router.get("/connectors")
async def list_connectors(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ConnectorConfig).order_by(ConnectorConfig.id))).scalars().all()
    return [_serialize_connector(r) for r in rows]


@router.post("/connectors", status_code=201)
async def create_connector(
    payload: ConnectorCreateRequest,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    ok_url, reason = validate_outbound_url(payload.base_url)
    if not ok_url:
        raise HTTPException(status_code=400, detail=reason)
    conn = ConnectorConfig(
        name=payload.name.strip(),
        connector_type=payload.connector_type,
        base_url=payload.base_url.strip(),
        auth_type=payload.auth_type,
        credentials_json=encrypt_credentials_dict(payload.credentials_json),
        query_config_json=payload.query_config_json,
        is_enabled=payload.is_enabled,
        poll_interval_seconds=payload.poll_interval_seconds,
        last_test_status="untested",
    )
    db.add(conn)
    await db.commit()
    await db.refresh(conn)
    return _serialize_connector(conn)


@router.put("/connectors/{connector_id}")
async def update_connector(
    connector_id: int,
    payload: ConnectorUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    conn = (await db.execute(select(ConnectorConfig).where(ConnectorConfig.id == connector_id))).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Bağlayıcı bulunamadı.")
    if payload.name is not None:
        conn.name = payload.name.strip()
    if payload.base_url is not None:
        ok_url, reason = validate_outbound_url(payload.base_url)
        if not ok_url:
            raise HTTPException(status_code=400, detail=reason)
        conn.base_url = payload.base_url.strip()
    if payload.auth_type is not None:
        conn.auth_type = payload.auth_type
    if payload.credentials_json is not None:
        merged = dict(conn.credentials_json or {})
        encrypted_new = encrypt_credentials_dict(payload.credentials_json)
        for k, v in encrypted_new.items():
            if v and v != "••••••••":
                merged[k] = v
        conn.credentials_json = merged
    if payload.query_config_json is not None:
        conn.query_config_json = payload.query_config_json
    if payload.is_enabled is not None:
        conn.is_enabled = payload.is_enabled
    if payload.poll_interval_seconds is not None:
        conn.poll_interval_seconds = payload.poll_interval_seconds

    await db.commit()
    await db.refresh(conn)
    return _serialize_connector(conn)


@router.delete("/connectors/{connector_id}")
async def delete_connector(
    connector_id: int,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    conn = (await db.execute(select(ConnectorConfig).where(ConnectorConfig.id == connector_id))).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Bağlayıcı bulunamadı.")
    await db.delete(conn)
    await db.commit()
    return {"status": "deleted", "id": connector_id}


@router.post("/connectors/{connector_id}/test")
async def run_connector_test(connector_id: int, db: AsyncSession = Depends(get_db)):
    conn = (await db.execute(select(ConnectorConfig).where(ConnectorConfig.id == connector_id))).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Bağlayıcı bulunamadı.")
    ok, msg = await test_connector(conn.connector_type, conn.base_url, conn.auth_type, conn.credentials_json or {})
    conn.last_tested_at = datetime.now(timezone.utc)
    conn.last_test_status = "ok" if ok else "failed"
    conn.last_test_message = msg
    await db.commit()
    return {"ok": ok, "status": conn.last_test_status, "message": msg}


@router.post("/connectors/{connector_id}/pull")
async def run_connector_pull(connector_id: int, db: AsyncSession = Depends(get_db)):
    conn = (await db.execute(select(ConnectorConfig).where(ConnectorConfig.id == connector_id))).scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Bağlayıcı bulunamadı.")
    res = await pull_from_connector(
        conn.connector_type,
        conn.base_url,
        conn.auth_type,
        conn.credentials_json or {},
        conn.query_config_json or {},
    )
    now = datetime.now(timezone.utc)
    if res["ok"]:
        conn.last_pulled_at = now
        if res["metrics"]:
            for m in res["metrics"]:
                await _ensure_service_node(db, m["service_name"])
                db.add(
                    MetricSample(
                        service_name=m["service_name"],
                        timestamp=now,
                        p95_latency_ms=m.get("p95_latency_ms"),
                        error_rate_5xx=m.get("error_rate_5xx"),
                        cpu_cores=m.get("cpu_cores"),
                        anon_memory_mb=m.get("anon_memory_mb"),
                        db_pool_used=m.get("db_pool_used"),
                        request_rate=m.get("request_rate"),
                    )
                )
        if res["logs"]:
            await _persist_logs(db, res["logs"])
        if res["edges"]:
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
    return {
        "ok": res["ok"],
        "summary": res["summary"],
        "metrics_pulled": len(res["metrics"]),
        "logs_pulled": len(res["logs"]),
        "edges_pulled": len(res["edges"]),
    }


@router.get("/agents/snippets")
async def get_agent_install_snippets(
    request: Request,
    api_key: str | None = None,
    service_name: str = "prod-worker-01",
    server_url: str | None = None,
):
    settings = get_settings()
    key = api_key or settings.seed_default_api_key
    origin = (server_url or str(request.base_url).rstrip("/")).replace("http://backend:8000", "http://localhost:8080")

    docker_run = f"""docker run -d --name nexus-linux-agent --restart unless-stopped \\
  -e NEXUS_API_URL="{origin}" \\
  -e NEXUS_API_KEY="{key}" \\
  -e SERVICE_NAME="{service_name}" \\
  -e POLL_INTERVAL_SECONDS="15" \\
  -e LOG_PATHS="/var/log/syslog,/var/log/app/service.log" \\
  -v /proc:/host/proc:ro \\
  -v /sys/fs/cgroup:/host/cgroup:ro \\
  -v /var/log:/var/log:ro \\
  nexus-rca/linux-agent:latest"""

    systemd_unit = f"""# /etc/systemd/system/nexus-agent.service
[Unit]
Description=Nexus RCA Linux Telemetry & Log Collector
After=network-online.target

[Service]
Type=simple
Environment="NEXUS_API_URL={origin}"
Environment="NEXUS_API_KEY={key}"
Environment="SERVICE_NAME={service_name}"
Environment="POLL_INTERVAL_SECONDS=15"
Environment="LOG_PATHS=/var/log/syslog,/var/log/messages"
ExecStart=/usr/bin/python3 /opt/nexus-agent/agent.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target"""

    oc_apply = f"""# OpenShift (restricted-v2 SCC uyumlu) & Kubernetes DaemonSet kurulumu
oc new-project nexus-observability || kubectl create namespace nexus-observability
oc create secret generic nexus-rca-auth \\
  --from-literal=api-key='{key}' \\
  --from-literal=endpoint='{origin}' \\
  -n nexus-observability
oc apply -f agents/openshift-k8s/ocp-daemonset.yaml -n nexus-observability"""

    otel_yaml = f"""receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    timeout: 5s
    send_batch_size: 256

exporters:
  otlphttp/nexus:
    endpoint: "{origin}"
    headers:
      X-API-Key: "{key}"

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/nexus]
    metrics:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/nexus]
    logs:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/nexus]"""

    alertmanager_yaml = f"""receivers:
  - name: "nexus-rca-webhook"
    webhook_configs:
      - url: "{origin}/api/v1/webhooks/alertmanager"
        send_resolved: false"""

    return {
        "server_url": origin,
        "api_key_used": key,
        "docker_run": docker_run,
        "systemd_unit": systemd_unit,
        "oc_apply": oc_apply,
        "otel_collector_yaml": otel_yaml,
        "alertmanager_yaml": alertmanager_yaml,
    }
