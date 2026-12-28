"""Deterministic weather forecast and trip pant packing-limit tools."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.observability.tracing import traced_span
from app.schemas import ToolErrorResponse, TripPackingLimits
from app.storage.wardrobe_store import get_wardrobe_store


def fetch_destination_weather_forecast(destination: str, season: str) -> dict[str, Any]:
    """Fetch a deterministic 5-day weather forecast with cold-running thermal bands.

    Use this tool at the start of outfit planning whenever the destination city
    (Denver home week or a travel destination) is known. It maps daily highs into
    Alex Mercer's cold-running thermal bands (``>75F``, ``65-75F``, ``55-65F``,
    and ``<55F``).

    Args:
        destination: City name to look up (e.g., ``"Denver"``, ``"New York"``,
            ``"San Jose"``, ``"Lisbon"``, or ``"Mexico City"``).
        season: Optional season or trip type hint (e.g., ``"home"``, ``"winter"``,
            ``"spring"``, ``"work"``, ``"summer"``, or ``"warm"``). Pass an empty
            string if unspecified.

    Returns:
        Dict with ``status: "success"``, ``forecast`` (5 daily entries with
        ``weather_band`` and ``thermal_guidance``), and ``dominant_weather_band``;
        or a guided ``status: "error"`` dict listing valid destinations.
    """
    with traced_span(
        "tool.fetch_destination_weather_forecast",
        {"destination": destination, "season": season},
    ):
        if not destination or not destination.strip():
            return ToolErrorResponse(
                error_code="EMPTY_DESTINATION",
                error_message="Destination cannot be empty.",
                recovery_action=(
                    "Ask the user whether they are staying home in Denver or "
                    "traveling to a destination (New York, San Jose, Lisbon, Mexico City)."
                ),
            ).model_dump()

        store = get_wardrobe_store()
        forecast = store.get_weather_forecast(destination=destination, season=season)
        if forecast is None:
            available = [
                f"{fc.destination} ({fc.season})"
                for fc in store.list_weather_forecasts()
            ]
            return ToolErrorResponse(
                error_code="DESTINATION_NOT_FOUND",
                error_message=(
                    f"No synthetic forecast found for destination='{destination}', "
                    f"season='{season}'."
                ),
                recovery_action=f"Retry with one of the supported forecasts: {available}.",
            ).model_dump()

        band_counts: dict[str, int] = {}
        for day in forecast.days:
            if day.weather_band is not None:
                band_val = day.weather_band.value
                band_counts[band_val] = band_counts.get(band_val, 0) + 1
        dominant_band = (
            max(band_counts, key=lambda b: band_counts[b]) if band_counts else "55-65F"
        )

        return {
            "status": "success",
            "forecast": forecast.model_dump(mode="json"),
            "dominant_weather_band": dominant_band,
            "weather_bands_present": sorted(band_counts.keys()),
        }


def calculate_trip_packing_limits(nights: int, is_traveling: bool) -> dict[str, Any]:
    """Calculate maximum pants and wears-per-pant under the packing matrix.

    Use this tool for every Journey 1 plan to lock in exact trouser packing
    limits before filtering or composing outfits:
    - Home week (``is_traveling=False``): 5 distinct work outfits (up to 5 pants,
      max 1 wear per pant when 5 eligible pants are available).
    - Trip 0-4 nights: max 3 pants, max 2 wears each.
    - Trip 5-9 nights: max 3 pants, max 3 wears each.
    - Trip 10-16 nights: max 4 pants, max 4 wears each.

    Args:
        nights: Number of nights away from Denver (integer from 0 to 16).
            Pass ``0`` for a home week.
        is_traveling: ``True`` when traveling away from Denver; ``False`` for a
            Denver home workweek.

    Returns:
        Dict with ``status: "success"`` and ``limits`` matching
        ``TripPackingLimits``; or a guided ``status: "error"`` dict if ``nights``
        is outside 0-16.
    """
    with traced_span(
        "tool.calculate_trip_packing_limits",
        {"nights": nights, "is_traveling": is_traveling},
    ):
        if isinstance(nights, bool) or not isinstance(nights, int):
            return ToolErrorResponse(
                error_code="INVALID_NIGHTS_TYPE",
                error_message=f"Expected integer nights, got {type(nights).__name__}.",
                recovery_action="Provide an integer nights value between 0 and 16.",
            ).model_dump()

        if nights < 0 or nights > 16:
            return ToolErrorResponse(
                error_code="NIGHTS_OUT_OF_RANGE",
                error_message=f"Trip duration nights={nights} is outside supported range (0-16).",
                recovery_action="Provide a trip length between 0 and 16 nights.",
            ).model_dump()

        if not is_traveling:
            max_pants = 5
            max_wears = 1
            distinct_outfits = 5
            summary = (
                "Home week in Denver: plan 5 distinct Monday-Friday work outfits "
                "(up to 5 distinct eligible trousers; never repeat trousers on successive days)."
            )
        elif nights <= 4:
            max_pants = 3
            max_wears = 2
            distinct_outfits = min(5, max(nights + 1, 1))
            summary = (
                f"Short trip ({nights} nights): pack up to 3 pants with at most "
                "2 wears each; never wear the same pants on successive days."
            )
        elif nights <= 9:
            max_pants = 3
            max_wears = 3
            distinct_outfits = 5
            summary = (
                f"Medium trip ({nights} nights): pack up to 3 pants with at most "
                "3 wears each; never wear the same pants on successive days."
            )
        else:
            max_pants = 4
            max_wears = 4
            distinct_outfits = 5
            summary = (
                f"Extended trip ({nights} nights): pack up to 4 pants with at most "
                "4 wears each; never wear the same pants on successive days."
            )

        try:
            limits = TripPackingLimits(
                is_traveling=is_traveling,
                nights=nights,
                max_pants=max_pants,
                max_wears_per_pant=max_wears,
                distinct_outfits_required=distinct_outfits,
                rule_summary=summary,
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="PACKING_LIMIT_VALIDATION_ERROR",
                error_message=str(exc),
                recovery_action="Verify nights is an integer between 0 and 16.",
            ).model_dump()

        return {
            "status": "success",
            "limits": limits.model_dump(mode="json"),
        }
