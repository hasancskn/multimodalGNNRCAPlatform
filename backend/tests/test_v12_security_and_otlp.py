import gzip

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.logs.v1.logs_pb2 import LogRecord, ResourceLogs, ScopeLogs
from opentelemetry.proto.metrics.v1.metrics_pb2 import Gauge, Metric, NumberDataPoint, ResourceMetrics, ScopeMetrics
from opentelemetry.proto.resource.v1.resource_pb2 import Resource
from opentelemetry.proto.trace.v1.trace_pb2 import ResourceSpans, ScopeSpans, Span

from app.connectors.notifications import build_chatops_payload
from app.core.crypto import (
    decrypt_credentials_dict,
    decrypt_secret,
    encrypt_credentials_dict,
    encrypt_secret,
    redact_sensitive_text,
    validate_outbound_url,
)
from app.core.otlp_decoder import decode_otlp_payload


def test_fernet_secret_encryption_roundtrip():
    secret = "glsa_super_secret_grafana_token_2026"
    enc = encrypt_secret(secret)
    assert enc.startswith("enc::")
    assert secret not in enc
    assert decrypt_secret(enc) == secret
    # Backward compatibility for unencrypted legacy strings
    assert decrypt_secret("plain_legacy_key") == "plain_legacy_key"

    creds = {"username": "ops", "password": "MySecretPassword!", "token": "tok_12345"}
    enc_creds = encrypt_credentials_dict(creds)
    assert enc_creds["username"] == "ops"
    assert enc_creds["password"].startswith("enc::")
    assert enc_creds["token"].startswith("enc::")
    dec_creds = decrypt_credentials_dict(enc_creds)
    assert dec_creds == creds


def test_vlm_pii_and_secret_redaction():
    raw = (
        "Auth failed for admin@corp.example with Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NSJ9.signature123 "
        "and password=SuperSecret99 key=nxrca_live_demo_ingest_key_2026"
    )
    redacted = redact_sensitive_text(raw)
    assert "admin@corp.example" not in redacted
    assert "SuperSecret99" not in redacted
    assert "nxrca_live_demo_ingest_key_2026" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "<REDACTED_EMAIL>" in redacted
    assert "<REDACTED_KEY>" in redacted


def test_ssrf_guard_blocks_cloud_metadata_and_bad_schemes():
    ok, _ = validate_outbound_url("http://169.254.169.254/latest/meta-data/")
    assert ok is False

    ok, _ = validate_outbound_url("http://metadata.google.internal/computeMetadata/v1/")
    assert ok is False

    ok, _ = validate_outbound_url("file:///etc/passwd")
    assert ok is False

    ok, _ = validate_outbound_url("https://hooks.slack.com/services/T000/B000/XXXX", block_private_networks=True)
    assert ok is True

    ok_priv, _ = validate_outbound_url("http://10.0.0.5:9090", block_private_networks=True)
    assert ok_priv is False


def test_otlp_binary_protobuf_and_gzip_decoding():
    # 1. Logs Protobuf + gzip
    log_req = ExportLogsServiceRequest(
        resource_logs=[
            ResourceLogs(
                resource=Resource(attributes=[KeyValue(key="service.name", value=AnyValue(string_value="billing-service"))]),
                scope_logs=[
                    ScopeLogs(
                        log_records=[
                            LogRecord(severity_text="ERROR", body=AnyValue(string_value="Invoice DB deadlock detected"))
                        ]
                    )
                ],
            )
        ]
    )
    gz_bytes = gzip.compress(log_req.SerializeToString())
    parsed_logs = decode_otlp_payload(gz_bytes, "application/x-protobuf", "gzip", "logs")
    assert parsed_logs["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]["body"]["stringValue"] == "Invoice DB deadlock detected"

    # 2. Traces Protobuf
    trace_req = ExportTraceServiceRequest(
        resource_spans=[
            ResourceSpans(
                resource=Resource(attributes=[KeyValue(key="service.name", value=AnyValue(string_value="api-gateway"))]),
                scope_spans=[ScopeSpans(spans=[Span(name="GET /orders", span_id=b"\x01\x02\x03\x04\x05\x06\x07\x08")])],
            )
        ]
    )
    parsed_traces = decode_otlp_payload(trace_req.SerializeToString(), "application/x-protobuf", "", "traces")
    assert len(parsed_traces["resourceSpans"]) == 1

    # 3. Metrics Protobuf
    metric_req = ExportMetricsServiceRequest(
        resource_metrics=[
            ResourceMetrics(
                resource=Resource(attributes=[KeyValue(key="service.name", value=AnyValue(string_value="order-service"))]),
                scope_metrics=[
                    ScopeMetrics(
                        metrics=[
                            Metric(
                                name="http_server_latency_ms",
                                gauge=Gauge(data_points=[NumberDataPoint(as_double=1420.5)]),
                            )
                        ]
                    )
                ],
            )
        ]
    )
    parsed_metrics = decode_otlp_payload(metric_req.SerializeToString(), "application/x-protobuf", "", "metrics")
    assert parsed_metrics["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["name"] == "http_server_latency_ms"


def test_chatops_payload_formatters():
    sample = {
        "id": 7,
        "code": "INC-2026-007",
        "title": "Order DB Pool Exhaustion",
        "severity": "critical",
        "top_suspect_service": "order-service",
        "fault_category": "Database Connection Pool Exhaustion",
        "confidence": 0.93,
        "summary": "Connection pool saturated.",
    }
    slack = build_chatops_payload("slack", sample)
    assert "blocks" in slack and "order-service" in slack["text"]

    teams = build_chatops_payload("teams", sample)
    assert teams["@type"] == "MessageCard" and teams["themeColor"] == "DC2626"

    wh = build_chatops_payload("webhook", sample)
    assert wh["event"] == "nexus.incident.created" and wh["incident"]["code"] == "INC-2026-007"
