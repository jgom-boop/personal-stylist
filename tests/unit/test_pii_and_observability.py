"""Deterministic tests for PII redaction, structured JSON logging, and INTENT/OUTCOME."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest

from app.observability.intent_outcome import IntentOutcomePlugin
from app.observability.logging import PiiRedactionLogFilter, StructuredJsonFormatter
from app.observability.pii_redactor import redact_pii, redact_structure


def test_regex_pii_redaction() -> None:
    fake_api_key = "AIza" + "B" * 35
    sample = (
        f"Email alex.test@example.com phone 555-234-5678 SSN 123-45-6789 "
        f"card 4111-1111-1111-1111 key {fake_api_key}"
    )
    cleaned = redact_pii(sample)
    assert "alex.test@example.com" not in cleaned
    assert "555-234-5678" not in cleaned
    assert "123-45-6789" not in cleaned
    assert "4111-1111-1111-1111" not in cleaned
    assert fake_api_key not in cleaned
    assert "[REDACTED_EMAIL]" in cleaned
    assert "[REDACTED_PHONE]" in cleaned
    assert "[REDACTED_SSN]" in cleaned
    assert "[REDACTED_CARD]" in cleaned
    assert "[REDACTED_API_KEY]" in cleaned


def test_redact_structure_recursive() -> None:
    data = {
        "user": "alex.test@example.com",
        "nested": [{"phone": "(303) 555-0142"}],
    }
    cleaned = redact_structure(data)
    assert cleaned["user"] == "[REDACTED_EMAIL]"
    assert cleaned["nested"][0]["phone"] == "[REDACTED_PHONE]"


def test_structured_json_formatter_and_log_filter() -> None:
    formatter = StructuredJsonFormatter()
    log_filter = PiiRedactionLogFilter()
    record = logging.LogRecord(
        name="personal_stylist.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="User email alex.test@example.com called tool",
        args=(),
        exc_info=None,
    )
    record.session_id = "sess-42"
    record.tool_name = "fetch_destination_weather_forecast"
    record.correlation_id = "corr-123"
    record.record_type = "INTENT"
    record.latency_ms = 12.5

    assert log_filter.filter(record) is True
    payload = json.loads(formatter.format(record))
    assert payload["session_id"] == "sess-42"
    assert payload["tool_name"] == "fetch_destination_weather_forecast"
    assert payload["correlation_id"] == "corr-123"
    assert payload["record_type"] == "INTENT"
    assert payload["latency_ms"] == 12.5
    assert "alex.test@example.com" not in payload["message"]


@pytest.mark.asyncio
async def test_intent_outcome_plugin_correlates_records(
    caplog: pytest.LogCaptureFixture,
) -> None:
    plugin = IntentOutcomePlugin()
    tool = SimpleNamespace(name="check_wear_cooldown_status")
    tool_ctx = SimpleNamespace(
        function_call_id="fc-001",
        session=SimpleNamespace(id="sess-99"),
        agent_name="personal_stylist_coordinator",
    )

    with caplog.at_level(logging.INFO, logger="personal_stylist.intent_outcome"):
        await plugin.before_tool_callback(
            tool=tool,  # type: ignore[arg-type]
            tool_args={"item_id": "PT-001", "email": "alex.test@example.com"},
            tool_context=tool_ctx,  # type: ignore[arg-type]
        )
        await plugin.after_tool_callback(
            tool=tool,  # type: ignore[arg-type]
            tool_args={"item_id": "PT-001"},
            tool_context=tool_ctx,  # type: ignore[arg-type]
            result={"status": "success"},
        )

    assert len(caplog.records) == 2
    intent_rec, outcome_rec = caplog.records
    assert intent_rec.record_type == "INTENT"
    assert outcome_rec.record_type == "OUTCOME"
    assert intent_rec.correlation_id == outcome_rec.correlation_id
    assert outcome_rec.status == "success"
    assert isinstance(outcome_rec.latency_ms, float)
