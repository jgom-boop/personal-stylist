"""Weekly 6-part outfit ensemble generator sub-agent (Pro)."""

from __future__ import annotations

from google.adk.agents import Agent
from google.genai import types

from app.config import STYLIST_PRO_MODEL, build_gemini_model
from app.plugins.guardrails import DEFAULT_SAFETY_SETTINGS
from app.prompts import OUTFIT_COMPOSER_INSTRUCTION


def create_outfit_composer() -> Agent:
    """Create the Pro-tier weekly outfit synthesis sub-agent."""
    return Agent(
        name="outfit_composer",
        model=build_gemini_model(STYLIST_PRO_MODEL),
        description=(
            "Synthesizes a complete 6-part Monday-Friday heritage menswear outfit plan "
            "respecting weather bands, cooldowns, layering rules, and packing limits."
        ),
        instruction=OUTFIT_COMPOSER_INSTRUCTION,
        output_key="draft_weekly_plan",
        generate_content_config=types.GenerateContentConfig(
            temperature=0.2,
            safety_settings=DEFAULT_SAFETY_SETTINGS,
            thinking_config=types.ThinkingConfig(thinking_budget=1024),
        ),
    )
