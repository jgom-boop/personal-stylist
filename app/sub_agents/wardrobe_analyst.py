"""Parallel branch 2: Wardrobe inventory & cooldown analyst sub-agent (Flash)."""

from __future__ import annotations

from google.adk.agents import Agent
from google.genai import types

from app.config import STYLIST_FAST_MODEL, build_gemini_model
from app.plugins.guardrails import DEFAULT_SAFETY_SETTINGS
from app.prompts import WARDROBE_ANALYST_INSTRUCTION
from app.tools.wardrobe_tools import (
    check_wear_cooldown_status,
    query_eligible_wardrobe_items,
)


def create_wardrobe_analyst() -> Agent:
    """Create the isolated-context wardrobe cooldown analyst sub-agent."""
    return Agent(
        name="wardrobe_analyst",
        model=build_gemini_model(STYLIST_FAST_MODEL),
        description=(
            "Queries the synthetic wardrobe catalog and wear log to identify eligible "
            "items, cooldown exclusions, and the most recently worn trouser."
        ),
        instruction=WARDROBE_ANALYST_INSTRUCTION,
        include_contents="none",
        output_key="eligible_wardrobe_brief",
        tools=[query_eligible_wardrobe_items, check_wear_cooldown_status],
        generate_content_config=types.GenerateContentConfig(
            temperature=0.1,
            safety_settings=DEFAULT_SAFETY_SETTINGS,
        ),
    )
