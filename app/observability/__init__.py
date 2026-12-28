"""Observability package for logging, intent/outcome tracking, tracing, and PII."""

from app.observability.intent_outcome import IntentOutcomePlugin
from app.observability.logging import (
    PiiRedactionLogFilter,
    StructuredJsonFormatter,
    StructuredLogHandler,
    configure_logging,
    get_logger,
)
from app.observability.pii_redactor import PiiRedactor, redact_pii, redact_structure
from app.observability.tracing import configure_tracing, get_tracer, traced_span

__all__ = [
    "IntentOutcomePlugin",
    "PiiRedactionLogFilter",
    "PiiRedactor",
    "StructuredJsonFormatter",
    "StructuredLogHandler",
    "configure_logging",
    "configure_tracing",
    "get_logger",
    "get_tracer",
    "redact_pii",
    "redact_structure",
    "traced_span",
]
