"""Async background memory consolidation and persistent local SQLite memory store."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.memory import BaseMemoryService
from google.adk.memory.base_memory_service import SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.sessions import Session
from google.genai import types

from app.config import get_settings
from app.observability.logging import get_logger
from app.observability.pii_redactor import redact_pii, redact_structure

logger = get_logger("async_memory")

# Keep strong references to background tasks so they are not garbage-collected.
_BACKGROUND_TASKS: set[asyncio.Task[Any]] = set()


class SqliteMemoryService(BaseMemoryService):
    """Lightweight persistent SQLite-backed memory service for local dev and CI."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        settings = get_settings()
        self.db_path = Path(db_path) if db_path else Path(settings.sqlite_db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stylist_memories (
                    memory_id TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _store_entry(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str | None,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        clean_text = redact_pii(text).strip()
        if not clean_text:
            return
        clean_meta = redact_structure(metadata or {})
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO stylist_memories
                    (memory_id, app_name, user_id, session_id, text, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    app_name,
                    user_id,
                    session_id,
                    clean_text,
                    json.dumps(clean_meta),
                    datetime.now(tz=UTC).isoformat(),
                ),
            )
            conn.commit()

    async def add_session_to_memory(self, session: Session) -> None:
        """Persist PII-redacted text summaries from session events to SQLite."""
        snippets: list[str] = []
        for event in getattr(session, "events", []) or []:
            content = getattr(event, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                text = getattr(part, "text", None)
                if isinstance(text, str) and text.strip():
                    snippets.append(redact_pii(text.strip()))
        if not snippets:
            return
        summary = " | ".join(snippets[-6:])[:2000]
        self._store_entry(
            app_name=session.app_name,
            user_id=session.user_id,
            session_id=session.id,
            text=summary,
            metadata={"source": "session_consolidation"},
        )

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        """Return matching persisted memories using case-insensitive keyword overlap."""
        tokens = [tok.lower() for tok in redact_pii(query).split() if len(tok) > 2]
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT memory_id, text, metadata_json, created_at
                FROM stylist_memories
                WHERE app_name = ? AND user_id = ?
                ORDER BY created_at DESC
                LIMIT 25
                """,
                (app_name, user_id),
            ).fetchall()

        memories: list[MemoryEntry] = []
        for row in rows:
            text_lower = str(row["text"]).lower()
            if not tokens or any(tok in text_lower for tok in tokens):
                memories.append(
                    MemoryEntry(
                        id=str(row["memory_id"]),
                        content=types.Content(
                            role="user",
                            parts=[types.Part.from_text(text=str(row["text"]))],
                        ),
                        custom_metadata=json.loads(str(row["metadata_json"])),
                        timestamp=str(row["created_at"]),
                    )
                )
            if len(memories) >= 5:
                break
        return SearchMemoryResponse(memories=memories)


def _persist_preference_snapshot(snapshot: dict[str, Any]) -> None:
    """Write a PII-redacted preference snapshot into SQLite memory storage."""
    clean_snapshot = redact_structure(snapshot)
    store = SqliteMemoryService()
    store._store_entry(
        app_name=str(clean_snapshot.get("app_name", "app")),
        user_id=str(clean_snapshot.get("user_id", "default")),
        session_id=str(clean_snapshot.get("session_id", "unknown")),
        text=json.dumps(clean_snapshot, sort_keys=True),
        metadata={"source": "after_agent_callback"},
    )


async def _consolidate_memory_task(
    callback_context: CallbackContext,
    snapshot: dict[str, Any],
) -> None:
    """Background coroutine consolidating redacted session memory off request path."""
    try:
        clean_snapshot = redact_structure(snapshot)
        await asyncio.to_thread(_persist_preference_snapshot, clean_snapshot)
        try:
            await callback_context.add_session_to_memory()
        except Exception:
            # Memory Bank / service may be unconfigured in isolated unit tests.
            pass
        logger.info(
            "Completed background memory consolidation",
            extra={
                "session_id": str(clean_snapshot.get("session_id", "unknown")),
                "agent_name": str(clean_snapshot.get("agent_name", "unknown")),
                "status": "memory_consolidated",
            },
        )
    except Exception as exc:
        logger.warning(
            "Background memory consolidation failed: %s",
            redact_pii(str(exc)),
            extra={"status": "memory_consolidation_error"},
        )


def _on_task_done(task: asyncio.Task[Any]) -> None:
    _BACKGROUND_TASKS.discard(task)
    if not task.cancelled():
        exc = task.exception()
        if exc is not None:
            logger.warning(
                "Unhandled error in memory consolidation task: %s",
                redact_pii(str(exc)),
            )


async def schedule_background_memory_consolidation(
    callback_context: CallbackContext,
) -> types.Content | None:
    """After-agent callback scheduling async memory consolidation via create_task."""
    session = getattr(callback_context, "session", None)
    state = callback_context.state

    # Memory-poisoning defense: never persist turns blocked by policy guardrails.
    if state.get("guardrail_blocked"):
        logger.info(
            "Skipped memory consolidation for guardrail-blocked turn",
            extra={
                "session_id": getattr(session, "id", "unknown")
                if session
                else "unknown",
                "agent_name": getattr(callback_context, "agent_name", "unknown"),
                "status": "memory_skipped_blocked",
            },
        )
        return None

    raw_snapshot: dict[str, Any] = {
        "app_name": getattr(session, "app_name", "app") if session else "app",
        "user_id": getattr(callback_context, "user_id", "default"),
        "session_id": getattr(session, "id", "unknown") if session else "unknown",
        "agent_name": getattr(callback_context, "agent_name", "unknown"),
        "planning_request": redact_pii(str(state.get("planning_request", ""))),
        "approved_cooldown_overrides": redact_structure(
            list(state.get("approved_cooldown_overrides", []))
        ),
        "has_locked_plan": bool(state.get("locked_weekly_plan")),
        "timestamp": datetime.now(tz=UTC).isoformat(),
    }
    clean_snapshot = redact_structure(raw_snapshot)

    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(
            _consolidate_memory_task(callback_context, clean_snapshot)
        )
        _BACKGROUND_TASKS.add(task)
        task.add_done_callback(_on_task_done)
    except RuntimeError:
        await _consolidate_memory_task(callback_context, clean_snapshot)

    return None
