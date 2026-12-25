from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict[str, Any]


class CreateUserRequest(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=6)
    role: str = Field(default="SRE", pattern="^(Admin|SRE|Viewer)$")


class CreateApiKeyRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scopes: str = "ingest:all,webhooks:all,otlp:all"


class LogIngestItem(BaseModel):
    service_name: str
    timestamp: Optional[datetime] = None
    level: str = "INFO"
    message: str
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    host: Optional[str] = None


class LogIngestBatch(BaseModel):
    logs: list[LogIngestItem] = Field(default_factory=list)
    raw_text: Optional[str] = None
    default_service: str = "unknown-service"


class MetricIngestItem(BaseModel):
    service_name: str
    timestamp: Optional[datetime] = None
    p95_latency_ms: Optional[float] = None
    error_rate_5xx: Optional[float] = None
    cpu_cores: Optional[float] = None
    anon_memory_mb: Optional[float] = None
    rss_memory_mb: Optional[float] = None
    db_pool_used: Optional[float] = None
    request_rate: Optional[float] = None
    metric_missing_ratio: float = 0.0
    extra: dict[str, Any] = Field(default_factory=dict)


class MetricIngestBatch(BaseModel):
    metrics: list[MetricIngestItem]


class TraceSpanItem(BaseModel):
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    parent_service: str
    child_service: str
    duration_ms: float = 10.0
    error: bool = False


class TraceIngestBatch(BaseModel):
    spans: list[TraceSpanItem]


class IncidentUpdateRequest(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(open|investigating|resolved)$")
    confirmed_root_cause: Optional[str] = None
    severity: Optional[str] = Field(default=None, pattern="^(critical|high|medium|low)$")


class WorkbenchDrainPreviewRequest(BaseModel):
    raw_logs: str


class WorkbenchAnalyzeRequest(BaseModel):
    title: str = "Manuel KNA Analizi"
    scenario_id: Optional[str] = None
    raw_logs: str = ""
    feature_mode: str = "T+LT"
    topology_text: Optional[str] = None
    metrics_json: Optional[dict[str, list[dict[str, Any]]]] = None
    image_urls: list[str] = Field(default_factory=list)
    save_as_incident: bool = True


class ConnectorCreateRequest(BaseModel):
    name: str
    connector_type: str = Field(pattern="^(prometheus|grafana|elk|loki|jaeger)$")
    base_url: str
    auth_type: str = Field(default="none", pattern="^(none|bearer|basic|api_key)$")
    credentials_json: dict[str, Any] = Field(default_factory=dict)
    query_config_json: dict[str, Any] = Field(default_factory=dict)
    is_enabled: bool = True
    poll_interval_seconds: int = Field(default=60, ge=15, le=3600)


class ConnectorUpdateRequest(BaseModel):
    name: Optional[str] = None
    base_url: Optional[str] = None
    auth_type: Optional[str] = None
    credentials_json: Optional[dict[str, Any]] = None
    query_config_json: Optional[dict[str, Any]] = None
    is_enabled: Optional[bool] = None
    poll_interval_seconds: Optional[int] = None


class ModelConfigUpdateRequest(BaseModel):
    active_feature_mode: Optional[str] = Field(default=None, pattern="^(T|T\\+LC|T\\+LT|T\\+LE)$")
    gnn_architecture: Optional[str] = None
    gat_heads: Optional[int] = Field(default=None, ge=1, le=8)
    gat_hidden_dim: Optional[int] = Field(default=None, ge=8, le=128)
    z_threshold: Optional[float] = Field(default=None, ge=1.5, le=15.0)
    window_seconds: Optional[int] = Field(default=None, ge=5, le=120)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    vlm_enabled: Optional[bool] = None
    vlm_provider_type: Optional[str] = None
    vlm_base_url: Optional[str] = None
    vlm_model_name: Optional[str] = None
    vlm_api_key: Optional[str] = None
    vlm_qlora_adapter: Optional[str] = None


class NodeUpsertRequest(BaseModel):
    name: str
    namespace: str = "production"
    tier: str = "core"
    language: str = "python"
    host: str = "cluster-node-01"


class EdgeUpsertRequest(BaseModel):
    source_service: str
    target_service: str
    call_rate: float = 10.0
    avg_latency_ms: float = 15.0
    error_rate: float = 0.0
    source_type: str = "manual"


class NotificationChannelCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    channel_type: str = Field(pattern="^(slack|teams|webhook)$")
    webhook_url: str = Field(min_length=8)
    signing_secret: str = ""
    min_severity: str = Field(default="high", pattern="^(critical|high|medium|low)$")
    is_enabled: bool = True


class NotificationChannelUpdateRequest(BaseModel):
    name: Optional[str] = None
    webhook_url: Optional[str] = None
    signing_secret: Optional[str] = None
    min_severity: Optional[str] = Field(default=None, pattern="^(critical|high|medium|low)$")
    is_enabled: Optional[bool] = None
