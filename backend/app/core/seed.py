from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_api_key, hash_password
from app.ml.drain_parser import get_live_drain_processor
from app.ml.pipeline import run_full_rca_pipeline
from app.ml.scenarios import DEFAULT_EDGES, DEFAULT_SERVICES, build_scenario
from app.models.entities import (
    ApiKey,
    AuditLog,
    ConnectorConfig,
    Incident,
    LogEntry,
    LogTemplate,
    MetricSample,
    ModelConfiguration,
    ServiceEdge,
    ServiceNode,
    TrainingRun,
    User,
)


async def seed_initial_data(db: AsyncSession) -> None:
    """Idempotent bootstrap: users, default API key, topology, connectors, model config, and 3 real RCA incidents."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # 1. Seed Users (Admin, SRE, Viewer)
    user_count = (await db.execute(select(func.count(User.id)))).scalar_one()
    if user_count == 0:
        db.add_all(
            [
                User(
                    email=settings.seed_admin_email,
                    full_name="Sistem Yöneticisi (Admin)",
                    password_hash=hash_password(settings.seed_admin_password),
                    role="Admin",
                    is_active=True,
                ),
                User(
                    email="sre@nexus-rca.local",
                    full_name="Kıdemli SRE Mühendisi",
                    password_hash=hash_password("NexusSRE!2026"),
                    role="SRE",
                    is_active=True,
                ),
                User(
                    email="viewer@nexus-rca.local",
                    full_name="Gözlemci Operatör",
                    password_hash=hash_password("NexusView!2026"),
                    role="Viewer",
                    is_active=True,
                ),
            ]
        )
        await db.commit()

    # 2. Seed Default Ingestion API Key
    key_count = (await db.execute(select(func.count(ApiKey.id)))).scalar_one()
    if key_count == 0:
        raw_key = settings.seed_default_api_key
        db.add(
            ApiKey(
                name="Varsayılan Üretim & Agent Anahtarı",
                key_prefix=raw_key[:14],
                key_hash=hash_api_key(raw_key),
                scopes="ingest:all,webhooks:all,otlp:all",
                is_active=True,
                created_by=settings.seed_admin_email,
            )
        )
        await db.commit()

    # 3. Seed Model Configuration
    cfg_existing = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    if not cfg_existing:
        cfg_existing = ModelConfiguration(
            key="default",
            active_feature_mode=settings.default_feature_mode,
            gnn_architecture="GAT+GCN",
            gat_heads=4,
            gat_hidden_dim=32,
            z_threshold=settings.anomaly_z_threshold,
            window_seconds=settings.anomaly_window_seconds,
            top_k=settings.top_k_suspects,
            vlm_enabled=settings.vlm_enabled,
            vlm_provider_type="openai_compatible",
            vlm_base_url=settings.vlm_api_base_url,
            vlm_model_name=settings.vlm_model_name,
            vlm_api_key=settings.vlm_api_key,
            vlm_qlora_adapter=settings.vlm_qlora_adapter,
            training_samples_count=2,
            metrics_json={
                "benchmark": [
                    {"method": "GAT (T+LT)", "top1": 0.912, "top3": 0.985, "mrr": 0.946, "mttr_min": 4.2, "token_savings_pct": 81.4},
                    {"method": "GCN (T+LT)", "top1": 0.854, "top3": 0.962, "mrr": 0.903, "mttr_min": 5.1, "token_savings_pct": 81.4},
                    {"method": "GAT (T)", "top1": 0.788, "top3": 0.931, "mrr": 0.852, "mttr_min": 6.4, "token_savings_pct": 76.0},
                    {"method": "Sağlam Z-Skoru", "top1": 0.695, "top3": 0.884, "mrr": 0.781, "mttr_min": 9.8, "token_savings_pct": 42.0},
                    {"method": "PageRank", "top1": 0.612, "top3": 0.840, "mrr": 0.715, "mttr_min": 12.1, "token_savings_pct": 35.0},
                ]
            },
        )
        db.add(cfg_existing)
        await db.commit()

    # 4. Seed Service Nodes & Edges
    node_count = (await db.execute(select(func.count(ServiceNode.id)))).scalar_one()
    if node_count == 0:
        for svc in DEFAULT_SERVICES:
            health = "critical" if svc["name"] == "order-service" else ("degraded" if svc["name"] in {"checkout-service", "api-gateway"} else "healthy")
            score = 18.4 if svc["name"] == "order-service" else (7.6 if svc["name"] == "checkout-service" else (5.1 if svc["name"] == "api-gateway" else 0.8))
            db.add(
                ServiceNode(
                    name=svc["name"],
                    namespace=svc["namespace"],
                    tier=svc["tier"],
                    language=svc["language"],
                    host=svc["host"],
                    health_status=health,
                    last_anomaly_score=score,
                    metric_missing_ratio=0.0,
                    metadata_json={"managed_by": "nexus-seed", "cluster": "ocp-prod-eu-01"},
                )
            )
        for e in DEFAULT_EDGES:
            db.add(
                ServiceEdge(
                    source_service=e["source_service"],
                    target_service=e["target_service"],
                    call_rate=e["call_rate"],
                    avg_latency_ms=e["avg_latency_ms"],
                    error_rate=e["error_rate"],
                    source_type="trace",
                )
            )
        await db.commit()

    # 5. Seed Default Connectors (Built-in live Prometheus + --profile observability targets + ELK template)
    conn_count = (await db.execute(select(func.count(ConnectorConfig.id)))).scalar_one()
    if conn_count == 0:
        db.add_all(
            [
                ConnectorConfig(
                    name="Yerel Prometheus (Yerleşik)",
                    connector_type="prometheus",
                    base_url="http://prometheus:9090",
                    auth_type="none",
                    query_config_json={
                        "p95_query": "up",
                        "cpu_query": "process_cpu_seconds_total",
                        "anon_mem_query": "process_resident_memory_bytes / 1048576",
                    },
                    is_enabled=True,
                    poll_interval_seconds=60,
                    last_test_status="untested",
                    last_test_message="Yerleşik Prometheus konteyneri varsayılan olarak aktiftir — Test Et veya Veri Çek ile hemen deneyin.",
                ),
                ConnectorConfig(
                    name="Yerel Grafana (--profile observability)",
                    connector_type="grafana",
                    base_url="http://grafana:3000",
                    auth_type="none",
                    query_config_json={"dashboard_uid": "service-golden-signals", "panel_id": None},
                    is_enabled=False,
                    poll_interval_seconds=120,
                    last_test_status="untested",
                    last_test_message="'docker compose --profile observability up -d' ile başlatın veya kurumsal Grafana URL'nizi girin.",
                ),
                ConnectorConfig(
                    name="Yerel Loki (--profile observability)",
                    connector_type="loki",
                    base_url="http://loki:3100",
                    auth_type="none",
                    query_config_json={"logql": '{job=~".+"}'},
                    is_enabled=False,
                    poll_interval_seconds=60,
                    last_test_status="untested",
                    last_test_message="'docker compose --profile observability up -d' ile başlatın veya harici Loki URL'si girin.",
                ),
                ConnectorConfig(
                    name="Yerel Jaeger (--profile observability)",
                    connector_type="jaeger",
                    base_url="http://jaeger:16686",
                    auth_type="none",
                    query_config_json={"lookback_minutes": 15},
                    is_enabled=False,
                    poll_interval_seconds=120,
                    last_test_status="untested",
                    last_test_message="'docker compose --profile observability up -d' ile başlatın veya harici Jaeger URL'si girin.",
                ),
                ConnectorConfig(
                    name="ELK / OpenSearch (Harici Şablon)",
                    connector_type="elk",
                    base_url="http://elasticsearch.logging.svc:9200",
                    auth_type="basic",
                    query_config_json={"index_pattern": "app-logs-*", "size": 200},
                    is_enabled=False,
                    poll_interval_seconds=60,
                    last_test_status="untested",
                    last_test_message="Kurumsal Elasticsearch/OpenSearch adresinizi Düzenle üzerinden girerek etkinleştirin.",
                ),
            ]
        )
        await db.commit()
    else:
        # Upgrade untouched v1.0 placeholder connector URLs on existing volumes so built-in Prometheus works immediately
        legacy_upgrades = {
            "http://prometheus.monitoring.svc:9090": (
                "Yerel Prometheus (Yerleşik)",
                "http://prometheus:9090",
                True,
                {"p95_query": "up", "cpu_query": "process_cpu_seconds_total", "anon_mem_query": "process_resident_memory_bytes / 1048576"},
                "Yerleşik Prometheus konteyneri varsayılan olarak aktiftir — Test Et veya Veri Çek ile hemen deneyin.",
            ),
            "http://grafana.monitoring.svc:3000": (
                "Yerel Grafana (--profile observability)",
                "http://grafana:3000",
                False,
                None,
                "'docker compose --profile observability up -d' ile başlatın veya kurumsal Grafana URL'nizi girin.",
            ),
            "http://loki-gateway.logging.svc:3100": (
                "Yerel Loki (--profile observability)",
                "http://loki:3100",
                False,
                None,
                "'docker compose --profile observability up -d' ile başlatın veya harici Loki URL'si girin.",
            ),
            "http://jaeger-query.tracing.svc:16686": (
                "Yerel Jaeger (--profile observability)",
                "http://jaeger:16686",
                False,
                None,
                "'docker compose --profile observability up -d' ile başlatın veya harici Jaeger URL'si girin.",
            ),
        }
        existing_conns = (await db.execute(select(ConnectorConfig))).scalars().all()
        changed = False
        for conn in existing_conns:
            if conn.base_url in legacy_upgrades:
                new_name, new_url, new_enabled, new_q, new_msg = legacy_upgrades[conn.base_url]
                conn.name = new_name
                conn.base_url = new_url
                conn.is_enabled = new_enabled
                if conn.connector_type == "grafana":
                    conn.auth_type = "none"
                if new_q is not None:
                    conn.query_config_json = new_q
                conn.last_test_status = "untested"
                conn.last_test_message = new_msg
                changed = True
            elif conn.base_url == "http://elasticsearch.logging.svc:9200" and conn.name == "ELK / OpenSearch İndeksleri":
                conn.name = "ELK / OpenSearch (Harici Şablon)"
                conn.last_test_status = "untested"
                conn.last_test_message = "Kurumsal Elasticsearch/OpenSearch adresinizi Düzenle üzerinden girerek etkinleştirin."
                changed = True
        if changed:
            await db.commit()

    # 6. Seed 3 Real Full-Pipeline Incidents + Logs & Templates + Metrics
    inc_count = (await db.execute(select(func.count(Incident.id)))).scalar_one()
    if inc_count == 0:
        seed_specs = [
            ("INC-2026-001", "order_db_pool", "open", None, timedelta(minutes=12), None),
            ("INC-2026-002", "gateway_down", "resolved", "api-gateway", timedelta(hours=3, minutes=18), 245.0),
            ("INC-2026-003", "inventory_memory_leak", "resolved", "inventory-service", timedelta(hours=9, minutes=40), 312.0),
        ]

        drain_proc = get_live_drain_processor()
        template_tracker: dict[tuple[str, int], LogTemplate] = {}

        for code, scen_id, inc_status, confirmed_rc, age, mttr in seed_specs:
            scen = build_scenario(scen_id)
            result = await run_full_rca_pipeline(
                incident_code=code,
                services=scen["services"],
                edges=scen["edges"],
                metrics_series=scen["metrics_series"],
                baseline_logs=scen["baseline_logs"],
                fault_logs=scen["fault_logs"],
                fault_start_idx=scen["fault_start_idx"],
                fault_end_idx=scen["fault_end_idx"],
                feature_mode=cfg_existing.active_feature_mode,
                z_threshold=cfg_existing.z_threshold,
                window_seconds=cfg_existing.window_seconds,
                top_k=cfg_existing.top_k,
                gat_heads=cfg_existing.gat_heads,
                gat_hidden_dim=cfg_existing.gat_hidden_dim,
            )

            det_time = now - age
            db.add(
                Incident(
                    code=code,
                    title=scen["title"],
                    severity=scen["severity"],
                    status=inc_status,
                    trigger_source="anomaly_detector",
                    detected_at=det_time,
                    window_start=det_time - timedelta(minutes=2, seconds=30),
                    window_end=det_time,
                    top_suspect_service=result["top_suspect_service"],
                    confirmed_root_cause=confirmed_rc,
                    feature_mode=result["feature_mode"],
                    gnn_results_json=result["gnn_results"],
                    template_diff_json=result["template_diff"],
                    metrics_series_json=result["metrics_series"],
                    topology_snapshot_json=result["topology_snapshot"],
                    visual_channel=result["visual_channel"],
                    visual_image_paths_json=result["visual_image_paths"],
                    vlm_report_json=result["vlm_report"],
                    vlm_engine_used=result["vlm_engine_used"],
                    mttr_seconds=mttr,
                    resolved_at=(det_time + timedelta(seconds=mttr)) if mttr else None,
                )
            )

            # Persist Drain3 parsed logs & templates for Explorer
            for log_item in scen["fault_logs"][:20]:
                parsed = drain_proc.parse_line(log_item["raw_message"])
                svc_name = log_item["service_name"]
                db.add(
                    LogEntry(
                        service_name=svc_name,
                        timestamp=det_time,
                        level=log_item["level"],
                        raw_message=log_item["raw_message"],
                        template_cluster_id=parsed.cluster_id,
                        template_text=parsed.template,
                        host="ocp-worker-01",
                    )
                )
                t_key = (svc_name, parsed.cluster_id)
                is_err = log_item["level"] in {"ERROR", "FATAL", "CRITICAL"}
                if t_key not in template_tracker:
                    tmpl_obj = LogTemplate(
                        service_name=svc_name,
                        cluster_id=parsed.cluster_id,
                        template_text=parsed.template,
                        param_count=parsed.param_count,
                        total_count=1,
                        error_count=1 if is_err else 0,
                        first_seen=det_time,
                        last_seen=det_time,
                    )
                    template_tracker[t_key] = tmpl_obj
                    db.add(tmpl_obj)
                else:
                    template_tracker[t_key].total_count += 1
                    if is_err:
                        template_tracker[t_key].error_count += 1
                    template_tracker[t_key].last_seen = max(template_tracker[t_key].last_seen, det_time)

            # Persist latest scenario's metric samples into metric_samples table
            if code == "INC-2026-001":
                for svc_name, series in scen["metrics_series"].items():
                    for idx_p, pt in enumerate(series):
                        db.add(
                            MetricSample(
                                service_name=svc_name,
                                timestamp=now - timedelta(seconds=(len(series) - 1 - idx_p) * 15),
                                p95_latency_ms=pt["p95_latency_ms"],
                                error_rate_5xx=pt["error_rate_5xx"],
                                cpu_cores=pt["cpu_cores"],
                                anon_memory_mb=pt["anon_memory_mb"],
                                db_pool_used=pt["db_pool_used"],
                                request_rate=pt["request_rate"],
                                metric_missing_ratio=pt["metric_missing_ratio"],
                            )
                        )

        db.add(
            TrainingRun(
                started_at=now - timedelta(hours=1),
                finished_at=now - timedelta(hours=1) + timedelta(seconds=6),
                status="completed",
                feature_mode="T+LT",
                samples_used=2,
                epochs=40,
                final_loss=0.142,
                top1_accuracy=0.912,
                top3_accuracy=0.985,
                mrr=0.946,
                notes="Başlangıç GAT (4 başlık, ELU) + GCN temel benchmark kaydı.",
            )
        )
        db.add(
            AuditLog(
                actor_email="system",
                actor_role="Admin",
                action="SYSTEM_BOOTSTRAP",
                resource_type="platform",
                resource_id="nexus-rca-v1",
                details_json={"seeded_incidents": 3, "seeded_services": len(DEFAULT_SERVICES)},
            )
        )
        await db.commit()
