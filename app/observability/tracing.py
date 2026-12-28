"""OpenTelemetry tracing configuration with Cloud Trace export and PII scrubbing."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter

from app.observability.pii_redactor import redact_structure

_TRACING_CONFIGURED = False


def configure_tracing(service_name: str = "personal-stylist") -> TracerProvider:
    """Initialize OpenTelemetry TracerProvider with CloudTraceSpanExporter when enabled."""
    global _TRACING_CONFIGURED
    existing = trace.get_tracer_provider()
    if _TRACING_CONFIGURED and isinstance(existing, TracerProvider):
        return existing

    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    enable_cloud_trace = os.environ.get(
        "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY", ""
    ).lower() in ("true", "1", "yes") or os.environ.get(
        "ENABLE_CLOUD_TRACE", ""
    ).lower() in ("true", "1", "yes")

    if enable_cloud_trace:
        try:
            from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

            # Agent Runtime injects numeric GOOGLE_CLOUD_PROJECT; prefer string ID.
            project_id = (
                os.environ.get("FIRESTORE_PROJECT_ID")
                or os.environ.get("GCP_SECRET_PROJECT")
                or os.environ.get("GOOGLE_CLOUD_PROJECT")
                or None
            )
            exporter: SpanExporter = CloudTraceSpanExporter(project_id=project_id)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        except Exception:
            # Keep tracing active with local in-process spans if exporter is unavailable.
            pass

    trace.set_tracer_provider(provider)
    _TRACING_CONFIGURED = True
    return provider


def get_tracer(name: str = "personal_stylist") -> trace.Tracer:
    """Return an OpenTelemetry tracer for custom tool and storage spans."""
    return trace.get_tracer(name)


@contextmanager
def traced_span(
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Iterator[trace.Span]:
    """Context manager creating a span with PII-redacted attributes."""
    tracer = get_tracer()
    with tracer.start_as_current_span(name) as span:
        if attributes:
            sanitized = redact_structure(attributes)
            for key, value in sanitized.items():
                if isinstance(value, (str, bool, int, float)):
                    span.set_attribute(key, value)
                else:
                    span.set_attribute(key, str(value))
        yield span
