"""Structured JSON logging with active PII redaction and Cloud Logging support."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import UTC, datetime
from typing import Any

from app.observability.pii_redactor import redact_pii, redact_structure

_EXTRA_KEYS = (
    "session_id",
    "agent_name",
    "tool_name",
    "correlation_id",
    "record_type",
    "latency_ms",
    "status",
    "error_code",
    "tool_args",
    "event_name",
)


class PiiRedactionLogFilter(logging.Filter):
    """Logging filter that scrubs PII from log messages and structured fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_pii(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(redact_structure(a) for a in record.args)
            elif isinstance(record.args, dict):
                record.args = redact_structure(record.args)
        for key in _EXTRA_KEYS:
            if hasattr(record, key):
                setattr(record, key, redact_structure(getattr(record, key)))
        return True


class StructuredJsonFormatter(logging.Formatter):
    """Emit single-line JSON log records suitable for Cloud Logging ingestion."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(tz=UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_pii(record.getMessage()),
        }
        for key in _EXTRA_KEYS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = redact_structure(value)
        if record.exc_info:
            payload["exception"] = redact_pii(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


class StructuredLogHandler(logging.StreamHandler):
    """Structured JSON stdout handler with PII redaction."""

    def __init__(self) -> None:
        super().__init__(stream=sys.stdout)
        self.setFormatter(StructuredJsonFormatter())
        self.addFilter(PiiRedactionLogFilter())


_CONFIGURED = False


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root app logging once with structured JSON and optional Cloud Logging."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    logger = logging.getLogger("personal_stylist")
    logger.setLevel(level)
    logger.propagate = False
    logger.handlers.clear()

    enable_cloud_logging = os.environ.get("ENABLE_CLOUD_LOGGING", "").lower() in (
        "true",
        "1",
        "yes",
    ) or bool(os.environ.get("GOOGLE_CLOUD_AGENT_ENGINE_ID"))

    # Always emit single-line structured JSON to stdout so Agent Runtime and
    # Cloud Logging parse record_type, correlation_id, tool_name, and latency_ms
    # directly into jsonPayload (and keep PII scrubbed).
    stdout_handler = StructuredLogHandler()
    logger.addHandler(stdout_handler)

    # Also attach active PII redaction filter to ADK's built-in plugin loggers
    # so raw User Content never appears unredacted in LoggingPlugin stdout.
    pii_filter = PiiRedactionLogFilter()
    for adk_logger_name in (
        "google_adk",
        "google_adk.google.adk.plugins.logging_plugin",
    ):
        adk_logger = logging.getLogger(adk_logger_name)
        if not any(isinstance(f, PiiRedactionLogFilter) for f in adk_logger.filters):
            adk_logger.addFilter(pii_filter)

    if enable_cloud_logging:
        try:
            from google.cloud import logging as gcp_logging
            from google.cloud.logging.handlers import (
                StructuredLogHandler as GcpStructuredLogHandler,
            )

            gcp_client = gcp_logging.Client(
                project=(
                    os.environ.get("FIRESTORE_PROJECT_ID")
                    or os.environ.get("GCP_SECRET_PROJECT")
                    or os.environ.get("GOOGLE_CLOUD_PROJECT")
                    or None
                )
            )
            cloud_handler = GcpStructuredLogHandler(
                client=gcp_client,
                name="personal-stylist",
            )
            cloud_handler.addFilter(pii_filter)
            logger.addHandler(cloud_handler)
        except Exception:
            pass

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a structured logger under the ``personal_stylist`` namespace."""
    configure_logging()
    return logging.getLogger(f"personal_stylist.{name}")
