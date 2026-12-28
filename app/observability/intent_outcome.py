"""ADK plugin capturing correlated INTENT and OUTCOME logs for every tool call."""

from __future__ import annotations

import time
import uuid
from typing import Any

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools import BaseTool, ToolContext

from app.observability.logging import get_logger
from app.observability.pii_redactor import redact_pii, redact_structure

logger = get_logger("intent_outcome")


def _invocation_key(tool: BaseTool, tool_context: ToolContext) -> str:
    """Build a correlation lookup key scoped to a single tool invocation."""
    call_id = getattr(tool_context, "function_call_id", None) or ""
    session = getattr(tool_context, "session", None)
    session_id = getattr(session, "id", "unknown") if session else "unknown"
    return f"{session_id}:{tool.name}:{call_id}"


class IntentOutcomePlugin(BasePlugin):
    """Logs paired INTENT (before-tool) and OUTCOME (after-tool/error) records."""

    def __init__(self, name: str = "intent_outcome_plugin") -> None:
        super().__init__(name=name)
        self._inflight: dict[str, tuple[str, float]] = {}

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Emit an INTENT record with correlation_id before executing a tool."""
        correlation_id = str(uuid.uuid4())
        key = _invocation_key(tool, tool_context)
        self._inflight[key] = (correlation_id, time.perf_counter())

        session = getattr(tool_context, "session", None)
        session_id = getattr(session, "id", "unknown") if session else "unknown"
        agent_name = getattr(tool_context, "agent_name", "unknown")

        logger.info(
            "Tool invocation INTENT: %s",
            tool.name,
            extra={
                "record_type": "INTENT",
                "correlation_id": correlation_id,
                "session_id": session_id,
                "agent_name": agent_name,
                "tool_name": tool.name,
                "tool_args": redact_structure(tool_args),
                "status": "started",
            },
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Emit a correlated OUTCOME record with latency_ms after tool execution."""
        key = _invocation_key(tool, tool_context)
        correlation_id, started = self._inflight.pop(
            key, (str(uuid.uuid4()), time.perf_counter())
        )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)

        session = getattr(tool_context, "session", None)
        session_id = getattr(session, "id", "unknown") if session else "unknown"
        agent_name = getattr(tool_context, "agent_name", "unknown")

        status = "success"
        error_code: str | None = None
        if isinstance(result, dict) and result.get("status") == "error":
            status = "error"
            error_code = str(result.get("error_code", "TOOL_ERROR"))

        logger.info(
            "Tool invocation OUTCOME: %s (%s)",
            tool.name,
            status,
            extra={
                "record_type": "OUTCOME",
                "correlation_id": correlation_id,
                "session_id": session_id,
                "agent_name": agent_name,
                "tool_name": tool.name,
                "status": status,
                "error_code": error_code,
                "latency_ms": latency_ms,
            },
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Emit a correlated OUTCOME record when a tool raises an exception."""
        key = _invocation_key(tool, tool_context)
        correlation_id, started = self._inflight.pop(
            key, (str(uuid.uuid4()), time.perf_counter())
        )
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)

        session = getattr(tool_context, "session", None)
        session_id = getattr(session, "id", "unknown") if session else "unknown"
        agent_name = getattr(tool_context, "agent_name", "unknown")

        logger.error(
            "Tool invocation OUTCOME: %s (exception: %s)",
            tool.name,
            redact_pii(str(error)),
            extra={
                "record_type": "OUTCOME",
                "correlation_id": correlation_id,
                "session_id": session_id,
                "agent_name": agent_name,
                "tool_name": tool.name,
                "status": "exception",
                "error_code": type(error).__name__,
                "latency_ms": latency_ms,
            },
        )
        return None
