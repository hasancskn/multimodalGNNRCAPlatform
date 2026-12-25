"""Initial Nexus RCA schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=180), nullable=False),
        sa.Column("full_name", sa.String(length=180), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key_prefix", sa.String(length=24), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("scopes", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=180), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_api_keys_key_hash", "api_keys", ["key_hash"], unique=True)

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_email", sa.String(length=180), nullable=False),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=120), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_actor_email", "audit_logs", ["actor_email"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "service_nodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("namespace", sa.String(length=80), nullable=False),
        sa.Column("tier", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=48), nullable=False),
        sa.Column("host", sa.String(length=160), nullable=False),
        sa.Column("health_status", sa.String(length=32), nullable=False),
        sa.Column("last_anomaly_score", sa.Float(), nullable=False),
        sa.Column("metric_missing_ratio", sa.Float(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_service_nodes_name", "service_nodes", ["name"], unique=True)

    op.create_table(
        "service_edges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_service", sa.String(length=120), nullable=False),
        sa.Column("target_service", sa.String(length=120), nullable=False),
        sa.Column("call_rate", sa.Float(), nullable=False),
        sa.Column("avg_latency_ms", sa.Float(), nullable=False),
        sa.Column("error_rate", sa.Float(), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_service", "target_service", name="uq_service_edge"),
    )
    op.create_index("ix_service_edges_source_service", "service_edges", ["source_service"])
    op.create_index("ix_service_edges_target_service", "service_edges", ["target_service"])

    op.create_table(
        "metric_samples",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("service_name", sa.String(length=120), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("p95_latency_ms", sa.Float(), nullable=True),
        sa.Column("error_rate_5xx", sa.Float(), nullable=True),
        sa.Column("cpu_cores", sa.Float(), nullable=True),
        sa.Column("anon_memory_mb", sa.Float(), nullable=True),
        sa.Column("rss_memory_mb", sa.Float(), nullable=True),
        sa.Column("db_pool_used", sa.Float(), nullable=True),
        sa.Column("request_rate", sa.Float(), nullable=True),
        sa.Column("metric_missing_ratio", sa.Float(), nullable=False),
        sa.Column("extra_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_metric_samples_service_name", "metric_samples", ["service_name"])
    op.create_index("ix_metric_samples_timestamp", "metric_samples", ["timestamp"])
    op.create_index("ix_metric_service_ts", "metric_samples", ["service_name", "timestamp"])

    op.create_table(
        "log_templates",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("service_name", sa.String(length=120), nullable=False),
        sa.Column("cluster_id", sa.Integer(), nullable=False),
        sa.Column("template_text", sa.Text(), nullable=False),
        sa.Column("param_count", sa.Integer(), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("error_count", sa.Integer(), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("service_name", "cluster_id", name="uq_service_template_cluster"),
    )
    op.create_index("ix_log_templates_service_name", "log_templates", ["service_name"])

    op.create_table(
        "log_entries",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("service_name", sa.String(length=120), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sa.String(length=24), nullable=False),
        sa.Column("raw_message", sa.Text(), nullable=False),
        sa.Column("template_cluster_id", sa.Integer(), nullable=True),
        sa.Column("template_text", sa.Text(), nullable=True),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("span_id", sa.String(length=32), nullable=True),
        sa.Column("host", sa.String(length=120), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_log_entries_service_name", "log_entries", ["service_name"])
    op.create_index("ix_log_entries_timestamp", "log_entries", ["timestamp"])
    op.create_index("ix_log_entries_level", "log_entries", ["level"])
    op.create_index("ix_log_entries_template_cluster_id", "log_entries", ["template_cluster_id"])
    op.create_index("ix_log_service_ts", "log_entries", ["service_name", "timestamp"])

    op.create_table(
        "incidents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("severity", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("trigger_source", sa.String(length=48), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("top_suspect_service", sa.String(length=120), nullable=False),
        sa.Column("confirmed_root_cause", sa.String(length=120), nullable=True),
        sa.Column("feature_mode", sa.String(length=16), nullable=False),
        sa.Column("gnn_results_json", sa.JSON(), nullable=False),
        sa.Column("template_diff_json", sa.JSON(), nullable=False),
        sa.Column("metrics_series_json", sa.JSON(), nullable=False),
        sa.Column("topology_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("visual_channel", sa.String(length=48), nullable=False),
        sa.Column("visual_image_paths_json", sa.JSON(), nullable=False),
        sa.Column("vlm_report_json", sa.JSON(), nullable=False),
        sa.Column("vlm_engine_used", sa.String(length=120), nullable=False),
        sa.Column("mttr_seconds", sa.Float(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_incidents_code", "incidents", ["code"], unique=True)
    op.create_index("ix_incidents_severity", "incidents", ["severity"])
    op.create_index("ix_incidents_status", "incidents", ["status"])
    op.create_index("ix_incidents_detected_at", "incidents", ["detected_at"])

    op.create_table(
        "connector_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("connector_type", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=False),
        sa.Column("auth_type", sa.String(length=32), nullable=False),
        sa.Column("credentials_json", sa.JSON(), nullable=False),
        sa.Column("query_config_json", sa.JSON(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("poll_interval_seconds", sa.Integer(), nullable=False),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=32), nullable=True),
        sa.Column("last_test_message", sa.Text(), nullable=True),
        sa.Column("last_pulled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_connector_configs_connector_type", "connector_configs", ["connector_type"])

    op.create_table(
        "model_configurations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("active_feature_mode", sa.String(length=16), nullable=False),
        sa.Column("gnn_architecture", sa.String(length=32), nullable=False),
        sa.Column("gat_heads", sa.Integer(), nullable=False),
        sa.Column("gat_hidden_dim", sa.Integer(), nullable=False),
        sa.Column("z_threshold", sa.Float(), nullable=False),
        sa.Column("window_seconds", sa.Integer(), nullable=False),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("vlm_enabled", sa.Boolean(), nullable=False),
        sa.Column("vlm_provider_type", sa.String(length=48), nullable=False),
        sa.Column("vlm_base_url", sa.String(length=512), nullable=False),
        sa.Column("vlm_model_name", sa.String(length=128), nullable=False),
        sa.Column("vlm_api_key", sa.String(length=256), nullable=False),
        sa.Column("vlm_qlora_adapter", sa.String(length=256), nullable=False),
        sa.Column("last_trained_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_samples_count", sa.Integer(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )

    op.create_table(
        "training_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("feature_mode", sa.String(length=16), nullable=False),
        sa.Column("samples_used", sa.Integer(), nullable=False),
        sa.Column("epochs", sa.Integer(), nullable=False),
        sa.Column("final_loss", sa.Float(), nullable=False),
        sa.Column("top1_accuracy", sa.Float(), nullable=False),
        sa.Column("top3_accuracy", sa.Float(), nullable=False),
        sa.Column("mrr", sa.Float(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("training_runs")
    op.drop_table("model_configurations")
    op.drop_table("connector_configs")
    op.drop_table("incidents")
    op.drop_table("log_entries")
    op.drop_table("log_templates")
    op.drop_table("metric_samples")
    op.drop_table("service_edges")
    op.drop_table("service_nodes")
    op.drop_table("audit_logs")
    op.drop_table("api_keys")
    op.drop_table("users")
