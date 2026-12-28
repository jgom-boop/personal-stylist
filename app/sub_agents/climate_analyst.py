"""Parallel branch 1: Climate & trip packing analyst sub-agent (Flash)."""

from __future__ import annotations

from google.adk.agents import Agent
from google.genai import types

from app.config import STYLIST_FAST_MODEL, build_gemini_model
from app.plugins.guardrails import DEFAULT_SAFETY_SETTINGS
from app.prompts import CLIMATE_ANALYST_INSTRUCTION
from app.tools.weather_tools import (
    calculate_trip_packing_limits,
    fetch_destination_weather_forecast,
)


def create_climate_analyst() -> Agent:
    """Create the isolated-context climate and packing limit analyst sub-agent."""
    return Agent(
        name="climate_analyst",
        model=build_gemini_model(STYLIST_FAST_MODEL),
        description=(
            "Fetches deterministic 5-day weather forecasts with cold-running thermal "
            "bands and calculates trouser packing limits for home week or trips."
        ),
        instruction=CLIMATE_ANALYST_INSTRUCTION,
        include_contents="none",
        output_key="trip_climate_brief",
        tools=[fetch_destination_weather_forecast, calculate_trip_packing_limits],
        generate_content_config=types.GenerateContentConfig(
            temperature=0.1,
            safety_settings=DEFAULT_SAFETY_SETTINGS,
        ),
    )
