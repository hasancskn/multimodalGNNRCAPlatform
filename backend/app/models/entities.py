from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="Viewer")  # Admin, SRE, Viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    scopes: Mapped[str] = mapped_column(String(255), default="ingest:all,webhooks:all", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(180), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_email: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ServiceNode(Base):
    __tablename__ = "service_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    namespace: Mapped[str] = mapped_column(String(80), default="production", nullable=False)
    tier: Mapped[str] = mapped_column(String(64), default="backend", nullable=False)
    language: Mapped[str] = mapped_column(String(48), default="python", nullable=False)
    host: Mapped[str] = mapped_column(String(160), default="cluster-node-01", nullable=False)
    health_status: Mapped[str] = mapped_column(String(32), default="healthy", nullable=False)  # healthy, degraded, critical
    last_anomaly_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metric_missing_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ServiceEdge(Base):
    __tablename__ = "service_edges"
    __table_args__ = (UniqueConstraint("source_service", "target_service", name="uq_service_edge"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_service: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    target_service: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    call_rate: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=12.0, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="trace", nullable=False)  # trace, manual, agent
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class MetricSample(Base):
    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_service_ts", "service_name", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    p95_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_rate_5xx: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cpu_cores: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    anon_memory_mb: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rss_memory_mb: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    db_pool_used: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    request_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    metric_missing_ratio: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    extra_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class LogTemplate(Base):
    __tablename__ = "log_templates"
    __table_args__ = (UniqueConstraint("service_name", "cluster_id", name="uq_service_template_cluster"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    cluster_id: Mapped[int] = mapped_column(Integer, nullable=False)
    template_text: Mapped[str] = mapped_column(Text, nullable=False)
    param_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class LogEntry(Base):
    __tablename__ = "log_entries"
    __table_args__ = (Index("ix_log_service_ts", "service_name", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(24), default="INFO", nullable=False, index=True)
    raw_message: Mapped[str] = mapped_column(Text, nullable=False)
    template_cluster_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    template_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    trace_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    span_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    host: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), default="critical", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False, index=True)  # open, investigating, resolved
    trigger_source: Mapped[str] = mapped_column(String(48), default="anomaly_detector", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    top_suspect_service: Mapped[str] = mapped_column(String(120), nullable=False)
    confirmed_root_cause: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    feature_mode: Mapped[str] = mapped_column(String(16), default="T+LT", nullable=False)

    gnn_results_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    template_diff_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    metrics_series_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    topology_snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    visual_channel: Mapped[str] = mapped_column(String(48), default="synthetic_renderer", nullable=False)
    visual_image_paths_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    vlm_report_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    vlm_engine_used: Mapped[str] = mapped_column(String(120), default="deterministic_cv_fallback", nullable=False)

    mttr_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ConnectorConfig(Base):
    __tablename__ = "connector_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    connector_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # prometheus, grafana, elk, loki, jaeger
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    auth_type: Mapped[str] = mapped_column(String(32), default="none", nullable=False)  # none, bearer, basic, api_key
    credentials_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    query_config_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    last_tested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_test_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_pulled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ModelConfiguration(Base):
    __tablename__ = "model_configurations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="default")
    active_feature_mode: Mapped[str] = mapped_column(String(16), default="T+LT", nullable=False)
    gnn_architecture: Mapped[str] = mapped_column(String(32), default="GAT+GCN", nullable=False)
    gat_heads: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    gat_hidden_dim: Mapped[int] = mapped_column(Integer, default=32, nullable=False)
    z_threshold: Mapped[float] = mapped_column(Float, default=3.5, nullable=False)
    window_seconds: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, default=3, nullable=False)

    vlm_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    vlm_provider_type: Mapped[str] = mapped_column(String(48), default="openai_compatible", nullable=False)
    vlm_base_url: Mapped[str] = mapped_column(String(512), default="http://ollama:11434/v1", nullable=False)
    vlm_model_name: Mapped[str] = mapped_column(String(128), default="qwen2-vl:7b", nullable=False)
    vlm_api_key: Mapped[str] = mapped_column(String(256), default="ollama", nullable=False)
    vlm_qlora_adapter: Mapped[str] = mapped_column(String(256), default="", nullable=False)

    last_trained_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    training_samples_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    feature_mode: Mapped[str] = mapped_column(String(16), default="T+LT", nullable=False)
    samples_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    epochs: Mapped[int] = mapped_column(Integer, default=40, nullable=False)
    final_loss: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    top1_accuracy: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    top3_accuracy: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    mrr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    channel_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # slack, teams, webhook
    webhook_url: Mapped[str] = mapped_column(Text, nullable=False)  # encrypted with Fernet at rest
    signing_secret: Mapped[str] = mapped_column(Text, default="", nullable=False)  # encrypted with Fernet
    min_severity: Mapped[str] = mapped_column(String(24), default="high", nullable=False)  # critical, high, medium, low
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    last_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
