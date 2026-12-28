"""Deterministic tests for HITL confirmation-gated tools."""

from __future__ import annotations

from types import SimpleNamespace

from google.adk.tools.tool_confirmation import ToolConfirmation

from app.storage.wardrobe_store import WardrobeStore
from app.tools.hitl_tools import (
    approve_anchor_cooldown_override,
    approve_anchor_cooldown_override_tool,
    confirm_and_lock_weekly_plan,
    confirm_and_lock_weekly_plan_tool,
    requires_cooldown_override_approval,
)


def _mock_tool_context(
    confirmed: bool | None = None,
    state: dict | None = None,
) -> SimpleNamespace:
    confirmation = (
        ToolConfirmation(hint="Approve action?", confirmed=confirmed)
        if confirmed is not None
        else None
    )
    return SimpleNamespace(
        state=state if state is not None else {},
        tool_confirmation=confirmation,
    )


def test_hitl_wrappers_configured() -> None:
    assert confirm_and_lock_weekly_plan_tool._require_confirmation is True
    assert callable(approve_anchor_cooldown_override_tool._require_confirmation)


def test_requires_cooldown_override_predicate(isolated_store: WardrobeStore) -> None:
    _ = isolated_store
    assert (
        requires_cooldown_override_approval(
            item_id="SH-001", target_date="2026-12-28", reason="Client presentation"
        )
        is True
    )
    assert (
        requires_cooldown_override_approval(
            item_id="SH-004", target_date="2026-12-28", reason="Favorite flannel"
        )
        is False
    )


def test_confirm_and_lock_weekly_plan_honors_approval_and_denial(
    isolated_store: WardrobeStore,
) -> None:
    denied_ctx = _mock_tool_context(confirmed=False)
    denied = confirm_and_lock_weekly_plan(
        plan_summary="Denver Mon-Fri",
        week_start_date="2026-12-28",
        destination="Denver",
        tool_context=denied_ctx,  # type: ignore[arg-type]
    )
    assert denied["status"] == "cancelled"
    assert "locked_weekly_plan" not in denied_ctx.state

    approved_ctx = _mock_tool_context(confirmed=True, state={"draft_weekly_plan": "{}"})
    approved = confirm_and_lock_weekly_plan(
        plan_summary="Denver Mon-Fri approved",
        week_start_date="2026-12-28",
        destination="Denver",
        tool_context=approved_ctx,  # type: ignore[arg-type]
    )
    assert approved["status"] == "locked"
    persisted = isolated_store.get_locked_plan(approved["plan_id"])
    assert persisted is not None
    assert persisted["destination"] == "Denver"


def test_approve_anchor_cooldown_override_lifecycle(
    isolated_store: WardrobeStore,
) -> None:
    _ = isolated_store
    ctx_denied = _mock_tool_context(confirmed=False)
    assert (
        approve_anchor_cooldown_override(
            item_id="SH-001",
            target_date="2026-12-28",
            reason="Keynote",
            tool_context=ctx_denied,  # type: ignore[arg-type]
        )["status"]
        == "cancelled"
    )

    ctx_approved = _mock_tool_context(confirmed=True)
    res = approve_anchor_cooldown_override(
        item_id="SH-001",
        target_date="2026-12-28",
        reason="Keynote",
        tool_context=ctx_approved,  # type: ignore[arg-type]
    )
    assert res["status"] == "approved"
    assert "SH-001" in ctx_approved.state["approved_cooldown_overrides"]

    res_eligible = approve_anchor_cooldown_override(
        item_id="SH-004",
        target_date="2026-12-28",
        reason="Like it",
        tool_context=ctx_approved,  # type: ignore[arg-type]
    )
    assert res_eligible["status"] == "already_eligible"
