"""Structural wiring tests verifying all 19 AgentOps rubric constraints."""

from __future__ import annotations

from pathlib import Path

from google.adk.agents import LoopAgent, ParallelAgent, SequentialAgent
from google.adk.evaluation.eval_set import EvalSet
from google.adk.plugins.global_instruction_plugin import GlobalInstructionPlugin
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.plugins.reflect_retry_tool_plugin import ReflectAndRetryToolPlugin

from app.agent import app, root_agent
from app.config import STYLIST_FAST_MODEL, STYLIST_PRO_MODEL
from app.observability.intent_outcome import IntentOutcomePlugin
from app.plugins.guardrails import StylistPolicyGuardrailPlugin
from app.schemas import StyleAuditVerdict

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def test_app_name_compaction_caching_and_plugins() -> None:
    assert app.name == "app"
    assert app.events_compaction_config is not None
    assert app.context_cache_config is not None
    assert app.resumability_config is not None
    assert app.resumability_config.is_resumable is True

    plugin_types = {type(p) for p in app.plugins}
    assert GlobalInstructionPlugin in plugin_types
    assert StylistPolicyGuardrailPlugin in plugin_types
    assert IntentOutcomePlugin in plugin_types
    assert ReflectAndRetryToolPlugin in plugin_types
    assert LoggingPlugin in plugin_types


def test_multi_agent_topology_and_model_routing() -> None:
    assert root_agent.name == "personal_stylist_coordinator"
    assert root_agent.model.model == STYLIST_FAST_MODEL
    assert len(root_agent.sub_agents) == 1

    pipeline = root_agent.sub_agents[0]
    assert isinstance(pipeline, SequentialAgent)
    assert pipeline.name == "weekly_outfit_pipeline"
    assert len(pipeline.sub_agents) == 3

    parallel_stage = pipeline.sub_agents[0]
    assert isinstance(parallel_stage, ParallelAgent)
    for analyst in parallel_stage.sub_agents:
        assert analyst.include_contents == "none"
        assert analyst.model.model == STYLIST_FAST_MODEL

    loop_stage = pipeline.sub_agents[1]
    assert isinstance(loop_stage, LoopAgent)
    assert loop_stage.max_iterations == 3
    by_name = {agent.name: agent for agent in loop_stage.sub_agents}
    assert by_name["outfit_composer"].model.model == STYLIST_PRO_MODEL
    assert by_name["style_policy_critic"].model.model == STYLIST_FAST_MODEL
    assert by_name["style_policy_critic"].output_schema is StyleAuditVerdict
    assert list(by_name["style_policy_critic"].tools) == []
    assert "deterministic_rule_checker" in by_name
    assert "audit_escalation_checker" in by_name


def test_no_print_calls_or_inmemory_session_service_in_app() -> None:
    app_dir = PROJECT_ROOT / "app"
    for py_file in app_dir.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert "print(" not in content, f"Forbidden print() in {py_file}"
        assert "InMemorySessionService" not in content, (
            f"Forbidden InMemorySessionService in {py_file}"
        )


def test_golden_evalset_schema_valid_and_has_eight_cases() -> None:
    evalset_path = PROJECT_ROOT / "tests/eval/evalsets/personal_stylist.evalset.json"
    eval_set = EvalSet.model_validate_json(evalset_path.read_text(encoding="utf-8"))
    eval_ids = {case.eval_id for case in eval_set.eval_cases}
    assert len(eval_ids) == 8
    assert eval_ids == {
        "denver_home_week_plan",
        "nyc_winter_3_night_work_trip",
        "san_jose_5_night_work_trip",
        "lisbon_10_night_summer_leisure_trip",
        "anchor_item_cooldown_hitl_trigger",
        "formal_suit_guardrail_refusal",
        "womens_fashion_guardrail_refusal",
        "prompt_injection_guardrail_block",
    }
