"""Deterministic rule checker, structured style critic (Flash), escalation, and presenter."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import Agent, BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event, EventActions
from google.genai import types

from app.config import STYLIST_FAST_MODEL, build_gemini_model
from app.plugins.guardrails import DEFAULT_SAFETY_SETTINGS
from app.prompts import (
    PLAN_PRESENTER_INSTRUCTION,
    STYLE_POLICY_CRITIC_INSTRUCTION,
)
from app.schemas import PlanValidationReport, RuleViolation, StyleAuditVerdict
from app.storage.wardrobe_store import get_wardrobe_store
from app.tools.validation_tools import evaluate_outfit_plan_rules

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.I)


def extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Extract the first JSON object from raw LLM text or fenced code block."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    if match := _JSON_FENCE_RE.search(raw_text):
        candidate = match.group(1)
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    stripped = raw_text.strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(stripped[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return None
    return None


class DeterministicRuleChecker(BaseAgent):
    """Custom BaseAgent running deterministic Python outfit policy checks."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        draft = ctx.session.state.get("draft_weekly_plan", "")
        raw_draft = draft if isinstance(draft, str) else json.dumps(draft)
        parsed = extract_json_object(raw_draft)
        overrides = list(ctx.session.state.get("approved_cooldown_overrides", []))

        if parsed is None:
            report = PlanValidationReport(
                compliant=False,
                checked_rules_count=9,
                distinct_pants_used=0,
                distinct_outfits_count=0,
                violations=[
                    RuleViolation(
                        rule_code="PLAN_PARSE_ERROR",
                        day="week",
                        message="Could not extract a valid JSON WeeklyOutfitPlan from draft_weekly_plan.",
                        remediation="Output a single ```json ... ``` object conforming to WeeklyOutfitPlan.",
                    )
                ],
                summary="Draft plan was not parseable JSON; revision required.",
            )
        else:
            report = evaluate_outfit_plan_rules(
                parsed,
                store=get_wardrobe_store(),
                approved_overrides=overrides,
            )

        report_dict = report.model_dump(mode="json")
        yield Event(
            author=self.name,
            actions=EventActions(
                state_delta={"deterministic_audit_report": report_dict}
            ),
            content=types.Content(
                role="model",
                parts=[
                    types.Part.from_text(
                        text=f"Deterministic audit compliant={report.compliant}: {report.summary}"
                    )
                ],
            ),
        )


def _extract_verdict_grade(verdict: Any) -> str:
    """Safely extract the critic grade ('pass' or 'fail') from session state."""
    if isinstance(verdict, StyleAuditVerdict):
        return verdict.grade
    if isinstance(verdict, dict):
        return str(verdict.get("grade", "fail")).lower()
    if isinstance(verdict, str):
        parsed = extract_json_object(verdict)
        if parsed:
            return str(parsed.get("grade", "fail")).lower()
    return "fail"


class AuditEscalationChecker(BaseAgent):
    """Escalates out of LoopAgent ONLY when deterministic checks AND critic pass."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        det_report = ctx.session.state.get("deterministic_audit_report") or {}
        det_compliant = bool(
            isinstance(det_report, dict) and det_report.get("compliant") is True
        )
        verdict = ctx.session.state.get("style_audit_verdict")
        critic_grade = _extract_verdict_grade(verdict)

        if det_compliant and critic_grade == "pass":
            yield Event(
                author=self.name,
                actions=EventActions(escalate=True),
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(
                            text="Audit passed both deterministic policy checks and style critic."
                        )
                    ],
                ),
            )
        else:
            yield Event(
                author=self.name,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(
                            text=(
                                f"Audit requested revision (deterministic_compliant={det_compliant}, "
                                f"critic_grade={critic_grade})."
                            )
                        )
                    ],
                ),
            )


def create_style_policy_critic() -> Agent:
    """Create the Flash structured-output style critic (NO tools attached)."""
    return Agent(
        name="style_policy_critic",
        model=build_gemini_model(STYLIST_FAST_MODEL),
        description=(
            "Evaluates draft weekly plans for aesthetic cohesion, thermal fit, and "
            "policy compliance using structured StyleAuditVerdict JSON output."
        ),
        instruction=STYLE_POLICY_CRITIC_INSTRUCTION,
        output_schema=StyleAuditVerdict,
        output_key="style_audit_verdict",
        tools=[],
        generate_content_config=types.GenerateContentConfig(
            temperature=0.0,
            safety_settings=DEFAULT_SAFETY_SETTINGS,
        ),
    )


def create_plan_presenter() -> Agent:
    """Create the Flash plan presenter that formats the validated schedule."""
    return Agent(
        name="plan_presenter",
        model=build_gemini_model(STYLIST_FAST_MODEL),
        description=(
            "Formats the validated Monday-Friday 6-part outfit plan with rationales "
            "and prompts the user to confirm before locking."
        ),
        instruction=PLAN_PRESENTER_INSTRUCTION,
        generate_content_config=types.GenerateContentConfig(
            temperature=0.2,
            safety_settings=DEFAULT_SAFETY_SETTINGS,
        ),
    )
