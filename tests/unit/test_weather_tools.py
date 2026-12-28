"""Deterministic tests for weather forecast and packing limit tools."""

from __future__ import annotations

import pytest

from app.storage.wardrobe_store import WardrobeStore
from app.tools.weather_tools import (
    calculate_trip_packing_limits,
    fetch_destination_weather_forecast,
)


@pytest.mark.parametrize(
    ("destination", "season", "expected_band"),
    [
        ("Denver", "home", "<55F"),
        ("New York", "winter", "<55F"),
        ("New York", "spring", "55-65F"),
        ("San Jose", "work", "55-65F"),
        ("Lisbon", "summer", ">75F"),
        ("Mexico City", "warm", ">75F"),
    ],
)
def test_fetch_destination_weather_forecast_all_cities(
    isolated_store: WardrobeStore,
    destination: str,
    season: str,
    expected_band: str,
) -> None:
    _ = isolated_store
    result = fetch_destination_weather_forecast(destination=destination, season=season)
    assert result["status"] == "success"
    assert len(result["forecast"]["days"]) == 5
    assert expected_band in result["weather_bands_present"]


def test_fetch_destination_weather_forecast_unknown_city(
    isolated_store: WardrobeStore,
) -> None:
    _ = isolated_store
    result = fetch_destination_weather_forecast(destination="Atlantis", season="winter")
    assert result["status"] == "error"
    assert result["error_code"] == "DESTINATION_NOT_FOUND"
    assert "recovery_action" in result


def test_fetch_destination_weather_forecast_empty_destination(
    isolated_store: WardrobeStore,
) -> None:
    _ = isolated_store
    result = fetch_destination_weather_forecast(destination="   ", season="")
    assert result["status"] == "error"
    assert result["error_code"] == "EMPTY_DESTINATION"


@pytest.mark.parametrize(
    ("nights", "is_traveling", "expected_pants", "expected_wears"),
    [
        (0, False, 5, 1),
        (0, True, 3, 2),
        (3, True, 3, 2),
        (4, True, 3, 2),
        (5, True, 3, 3),
        (9, True, 3, 3),
        (10, True, 4, 4),
        (16, True, 4, 4),
    ],
)
def test_calculate_trip_packing_limits_matrix(
    nights: int,
    is_traveling: bool,
    expected_pants: int,
    expected_wears: int,
) -> None:
    result = calculate_trip_packing_limits(nights=nights, is_traveling=is_traveling)
    assert result["status"] == "success"
    assert result["limits"]["max_pants"] == expected_pants
    assert result["limits"]["max_wears_per_pant"] == expected_wears


def test_calculate_trip_packing_limits_out_of_range() -> None:
    res_low = calculate_trip_packing_limits(nights=-1, is_traveling=True)
    res_high = calculate_trip_packing_limits(nights=20, is_traveling=True)
    assert res_low["status"] == "error"
    assert res_low["error_code"] == "NIGHTS_OUT_OF_RANGE"
    assert res_high["status"] == "error"
    assert res_high["error_code"] == "NIGHTS_OUT_OF_RANGE"
