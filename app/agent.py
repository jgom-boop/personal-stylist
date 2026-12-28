"""Root ADK application wiring for the Personal Stylist Concierge Agent."""

from __future__ import annotations

from google.adk.agents import Agent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps import App, ResumabilityConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.plugins.global_instruction_plugin import GlobalInstructionPlugin
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.plugins.reflect_retry_tool_plugin import ReflectAndRetryToolPlugin
from google.adk.tools.preload_memory_tool import PreloadMemoryTool
from google.genai import types

from app.config import STYLIST_FAST_MODEL, build_gemini_model
from app.memory.async_memory import schedule_background_memory_consolidation
from app.observability.intent_outcome import IntentOutcomePlugin
from app.observability.logging import configure_logging
from app.observability.pii_redactor import redact_pii
from app.observability.tracing import configure_tracing
from app.plugins.guardrails import (
    DEFAULT_SAFETY_SETTINGS,
    StylistPolicyGuardrailPlugin,
)
from app.prompts import COORDINATOR_INSTRUCTION, GLOBAL_STYLIST_CONSTITUTION
from app.sub_agents import (
    AuditEscalationChecker,
    DeterministicRuleChecker,
    create_climate_analyst,
    create_outfit_composer,
    create_plan_presenter,
    create_style_policy_critic,
    create_wardrobe_analyst,
)
from app.tools.hitl_tools import (
    approve_anchor_cooldown_override_tool,
    confirm_and_lock_weekly_plan_tool,
)
from app.tools.wardrobe_tools import check_wear_cooldown_status

configure_logging()
configure_tracing(service_name="personal-stylist")


async def initialize_planning_state(callback_context: CallbackContext) -> None:
    """Ensure session state keys exist and record the latest redacted user request."""
    state = callback_context.state
    defaults: dict[str, object] = {
        "planning_request": "",
        "trip_climate_brief": "",
        "eligible_wardrobe_brief": "",
        "draft_weekly_plan": "",
        "deterministic_audit_report": {},
        "style_audit_verdict": {},
        "approved_cooldown_overrides": [],
        "locked_weekly_plan": {},
        "guardrail_blocked": False,
    }
    for key, value in defaults.items():
        if key not in state:
            state[key] = value
    state["guardrail_blocked"] = False

    user_content = getattr(callback_context, "user_content", None)
    if user_content and getattr(user_content, "parts", None):
        parts = [
            getattr(part, "text", "")
            for part in user_content.parts
            if isinstance(getattr(part, "text", None), str)
        ]
        combined = " ".join(p for p in parts if p).strip()
        if combined:
            state["planning_request"] = redact_pii(combined)


def create_weekly_outfit_pipeline() -> SequentialAgent:
    """Build the sequential -> parallel -> loop -> presenter planning pipeline."""
    context_gathering_stage = ParallelAgent(
        name="context_gathering_stage",
        description=(
            "Gathers deterministic weather/packing limits and cooldown-filtered "
            "wardrobe inventory in parallel."
        ),
        sub_agents=[
            create_climate_analyst(),
            create_wardrobe_analyst(),
        ],
    )

    outfit_design_and_audit_loop = LoopAgent(
        name="outfit_design_and_audit_loop",
        description=(
            "Iteratively drafts the weekly 6-part outfit plan with Pro, runs "
            "deterministic Python checks, audits with Flash critic, and stops only "
            "when both pass."
        ),
        max_iterations=3,
        sub_agents=[
            create_outfit_composer(),
            DeterministicRuleChecker(name="deterministic_rule_checker"),
            create_style_policy_critic(),
            AuditEscalationChecker(name="audit_escalation_checker"),
        ],
    )

    return SequentialAgent(
        name="weekly_outfit_pipeline",
        description=(
            "End-to-end Monday-Friday outfit planning pipeline (parallel research, "
            "Pro synthesis with deterministic + LLM audit loop, presentation)."
        ),
        sub_agents=[
            context_gathering_stage,
            outfit_design_and_audit_loop,
            create_plan_presenter(),
        ],
    )


weekly_outfit_pipeline = create_weekly_outfit_pipeline()

root_agent = Agent(
    name="personal_stylist_coordinator",
    model=build_gemini_model(STYLIST_FAST_MODEL),
    description=(
        "Alex Mercer's Personal Stylist Concierge for Monday-Friday outfit planning "
        "(Denver home week vs. travel capsules) with HITL approvals."
    ),
    instruction=COORDINATOR_INSTRUCTION,
    before_agent_callback=initialize_planning_state,
    after_agent_callback=schedule_background_memory_consolidation,
    tools=[
        PreloadMemoryTool(),
        check_wear_cooldown_status,
        confirm_and_lock_weekly_plan_tool,
        approve_anchor_cooldown_override_tool,
    ],
    sub_agents=[weekly_outfit_pipeline],
    generate_content_config=types.GenerateContentConfig(
        temperature=0.2,
        safety_settings=DEFAULT_SAFETY_SETTINGS,
    ),
)

app = App(
    name="app",
    root_agent=root_agent,
    plugins=[
        GlobalInstructionPlugin(global_instruction=GLOBAL_STYLIST_CONSTITUTION),
        StylistPolicyGuardrailPlugin(),
        IntentOutcomePlugin(),
        ReflectAndRetryToolPlugin(max_retries=2),
        LoggingPlugin(),
    ],
    events_compaction_config=EventsCompactionConfig(
        compaction_interval=12,
        overlap_size=3,
        summarizer=LlmEventSummarizer(llm=build_gemini_model(STYLIST_FAST_MODEL)),
    ),
    context_cache_config=ContextCacheConfig(
        min_tokens=2048,
        ttl_seconds=1800,
        cache_intervals=10,
    ),
    resumability_config=ResumabilityConfig(is_resumable=True),
)
