import gzip
import json
from typing import Any

from fastapi import HTTPException, Request
from google.protobuf.json_format import MessageToDict
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest


def decode_otlp_payload(raw_bytes: bytes, content_type: str, content_encoding: str, signal: str) -> dict[str, Any]:
    """
    Decode OTLP/HTTP payload supporting both:
      - application/x-protobuf (binary OTLP standard used by OpenTelemetry Collector)
      - application/json (OTLP/JSON)
    Also transparently decompresses gzip payloads.
    """
    data = raw_bytes
    if "gzip" in (content_encoding or "").lower():
        try:
            data = gzip.decompress(raw_bytes)
        except Exception:
            raise HTTPException(status_code=400, detail="Geçersiz gzip OTLP verisi.")

    ctype = (content_type or "application/json").lower()
    if "protobuf" in ctype or "x-protobuf" in ctype:
        msg_cls = {
            "traces": ExportTraceServiceRequest,
            "logs": ExportLogsServiceRequest,
            "metrics": ExportMetricsServiceRequest,
        }.get(signal)
        if msg_cls is None:
            raise HTTPException(status_code=400, detail=f"Bilinmeyen OTLP sinyal tipi: {signal}")
        try:
            pb_msg = msg_cls()
            pb_msg.ParseFromString(data)
            return MessageToDict(pb_msg, preserving_proto_field_name=False)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"OTLP Protobuf çözümlenemedi: {str(exc)[:140]}")

    try:
        return json.loads(data.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Geçersiz OTLP JSON yükü.")


async def parse_otlp_request(request: Request, signal: str) -> dict[str, Any]:
    raw = await request.body()
    return decode_otlp_payload(
        raw_bytes=raw,
        content_type=request.headers.get("content-type", "application/json"),
        content_encoding=request.headers.get("content-encoding", ""),
        signal=signal,
    )
