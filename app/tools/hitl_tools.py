"""Human-in-the-loop (HITL) gated tools with confirmation predicates."""

from __future__ import annotations

import uuid
from typing import Any

from google.adk.tools import FunctionTool, ToolContext

from app.observability.tracing import traced_span
from app.schemas import ToolErrorResponse
from app.storage.wardrobe_store import get_wardrobe_store
from app.tools.wardrobe_tools import check_wear_cooldown_status


def _is_confirmation_denied(tool_context: ToolContext) -> bool:
    """Return True if an explicit confirmation payload denied execution."""
    confirmation = getattr(tool_context, "tool_confirmation", None)
    if confirmation is None:
        return False
    return confirmation.confirmed is False


def requires_cooldown_override_approval(
    item_id: str,
    target_date: str,
    reason: str,
    **kwargs: Any,
) -> bool:
    """Conditional HITL predicate: require approval when anchor item is in cooldown.

    Returns ``True`` if ``item_id`` is currently inside its 28-day top buffer,
    inside its 14-day trouser buffer, was worn on the most recent workday, or
    cannot be verified cleanly. Returns ``False`` when the item is already
    eligible so unnecessary confirmation prompts are avoided.
    """
    _ = (reason, kwargs)
    status = check_wear_cooldown_status(item_id=item_id, target_date=target_date)
    if status.get("status") != "success":
        return True
    return bool(status.get("in_cooldown", True))


def confirm_and_lock_weekly_plan(
    plan_summary: str,
    week_start_date: str,
    destination: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Lock the validated Monday-Friday weekly outfit plan after user confirmation.

    Use this tool ONLY after presenting the complete 6-part Monday-Friday
    outfit schedule and receiving explicit human approval from the user to lock
    the plan into persistent storage.

    Args:
        plan_summary: Concise summary of the approved Monday-Friday outfits.
        week_start_date: Planning week start date in ISO format ``YYYY-MM-DD``.
        destination: Primary city for the week (e.g., ``"Denver"`` or ``"New York"``).

    Returns:
        Dict with ``status: "locked"``, ``plan_id``, ``week_start_date``,
        ``destination``, and ``locked_at``; or a structured ``status: "error"``
        / ``"cancelled"`` dict if confirmation was denied or inputs are invalid.
    """
    with traced_span(
        "tool.confirm_and_lock_weekly_plan",
        {"week_start_date": week_start_date, "destination": destination},
    ):
        if _is_confirmation_denied(tool_context):
            return {
                "status": "cancelled",
                "message": "User declined to lock the weekly plan. No state was modified.",
            }

        if not plan_summary.strip() or not destination.strip():
            return ToolErrorResponse(
                error_code="MISSING_PLAN_FIELDS",
                error_message="plan_summary and destination are required to lock a weekly plan.",
                recovery_action="Provide a non-empty summary and destination city.",
            ).model_dump()

        plan_id = f"plan-{week_start_date}-{uuid.uuid4().hex[:8]}"
        plan_data = {
            "summary": plan_summary.strip(),
            "draft_weekly_plan": tool_context.state.get("draft_weekly_plan", ""),
            "approved_cooldown_overrides": list(
                tool_context.state.get("approved_cooldown_overrides", [])
            ),
        }
        store = get_wardrobe_store()
        record = store.save_locked_plan(
            plan_id=plan_id,
            week_start_date=week_start_date.strip(),
            destination=destination.strip(),
            plan_data=plan_data,
        )
        tool_context.state["locked_weekly_plan"] = record
        return {
            "status": "locked",
            "plan_id": record["plan_id"],
            "week_start_date": record["week_start_date"],
            "destination": record["destination"],
            "locked_at": record["locked_at"],
        }


def approve_anchor_cooldown_override(
    item_id: str,
    target_date: str,
    reason: str,
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Approve an explicit cooldown override for a user-requested anchor piece.

    Use this tool when the user asks to anchor a specific wardrobe item that is
    inside its 28-day top buffer or 14-day trouser buffer. ADK automatically
    pauses for human confirmation whenever ``requires_cooldown_override_approval``
    returns ``True``.

    Args:
        item_id: Wardrobe item ID requested as an anchor (e.g., ``"SH-001"``).
        target_date: Planned wear date in ISO format ``YYYY-MM-DD``.
        reason: Short user rationale for overriding the rotation buffer.

    Returns:
        Dict with ``status: "approved"`` (or ``"already_eligible"`` /
        ``"cancelled"``), ``item_id``, and updated ``approved_cooldown_overrides``;
        or a structured ``status: "error"`` dict for invalid inputs.
    """
    with traced_span(
        "tool.approve_anchor_cooldown_override",
        {"item_id": item_id, "target_date": target_date},
    ):
        if _is_confirmation_denied(tool_context):
            return {
                "status": "cancelled",
                "item_id": item_id.strip().upper(),
                "message": "Cooldown override was declined. Select an eligible item instead.",
            }

        status = check_wear_cooldown_status(item_id=item_id, target_date=target_date)
        if status.get("status") != "success":
            return status

        normalized_id = str(status["item_id"]).upper()
        if not status.get("in_cooldown"):
            return {
                "status": "already_eligible",
                "item_id": normalized_id,
                "message": f"{normalized_id} is already outside its cooldown buffer; no override needed.",
                "approved_cooldown_overrides": list(
                    tool_context.state.get("approved_cooldown_overrides", [])
                ),
            }

        overrides: list[str] = list(
            tool_context.state.get("approved_cooldown_overrides", [])
        )
        if normalized_id not in overrides:
            overrides.append(normalized_id)
        tool_context.state["approved_cooldown_overrides"] = overrides

        return {
            "status": "approved",
            "item_id": normalized_id,
            "target_date": target_date,
            "reason": reason.strip(),
            "approved_cooldown_overrides": overrides,
        }


# Exported HITL FunctionTool wrappers registered on personal_stylist_coordinator.
confirm_and_lock_weekly_plan_tool = FunctionTool(
    confirm_and_lock_weekly_plan,
    require_confirmation=True,
)

approve_anchor_cooldown_override_tool = FunctionTool(
    approve_anchor_cooldown_override,
    require_confirmation=requires_cooldown_override_approval,
)
