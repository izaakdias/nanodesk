"""Tracing (OpenTelemetry) and structured JSON logs with PII masking.

Set ``OTEL_EXPORTER_OTLP_ENDPOINT`` to export spans (Jaeger locally, Cloud Trace
or Langfuse's OTLP endpoint in the cloud). Without it, tracing is a no-op.
"""

from __future__ import annotations

import json
import logging
import os

from opentelemetry import trace

from nanodesk.core.guards import mask_pii

tracer = trace.get_tracer("nanodesk")


def setup_tracing(service_name: str = "nanodesk") -> bool:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    return True


def _scrub(value: object) -> object:
    return mask_pii(value).text if isinstance(value, str) else value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname,
            "logger": record.name,
            "msg": _scrub(record.getMessage()),
        }
        ctx = trace.get_current_span().get_span_context()
        if ctx.is_valid:
            payload["trace_id"] = format(ctx.trace_id, "032x")
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            payload.update({k: _scrub(v) for k, v in fields.items()})
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
