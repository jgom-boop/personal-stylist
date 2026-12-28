"""Deterministic tests for SQLite WardrobeStore seeding and persistence."""

from __future__ import annotations

from collections import Counter
from itertools import pairwise

from app.storage.wardrobe_store import WardrobeStore


def test_synthetic_catalog_counts_and_rules(isolated_store: WardrobeStore) -> None:
    items = isolated_store.list_items()
    assert len(items) == 36

    counts = Counter(item.category.value for item in items)
    assert counts["shirt"] == 10
    assert counts["sweater"] == 7
    assert counts["pants"] == 6
    assert counts["outerwear"] == 4
    assert counts["shoes"] == 5
    assert counts["accessory"] == 4

    rules = isolated_store.get_rules()
    assert "Never wear the same pants on successive days - ever" in rules


def test_wear_log_and_no_consecutive_trousers(isolated_store: WardrobeStore) -> None:
    entries = isolated_store.get_wear_log()
    assert len(entries) == 25
    assert entries[-1].date == "2026-12-25"
    assert entries[-1].trouser_id == "PT-001"

    for prev, curr in pairwise(entries):
        assert prev.trouser_id != curr.trouser_id, (
            f"Wear log violated consecutive trouser rule: {prev.date} & {curr.date}"
        )


def test_weather_forecasts_loaded(isolated_store: WardrobeStore) -> None:
    forecasts = isolated_store.list_weather_forecasts()
    assert len(forecasts) == 6
    keys = {fc.key for fc in forecasts}
    assert keys == {
        "denver_home",
        "new_york_winter",
        "new_york_spring",
        "san_jose_work",
        "lisbon_summer_leisure",
        "mexico_city_warm_leisure",
    }


def test_save_and_retrieve_locked_plan(isolated_store: WardrobeStore) -> None:
    saved = isolated_store.save_locked_plan(
        plan_id="plan-test-001",
        week_start_date="2026-12-28",
        destination="Denver",
        plan_data={"summary": "Approved Mon-Fri plan"},
    )
    fetched = isolated_store.get_locked_plan("plan-test-001")
    assert fetched is not None
    assert fetched["plan_id"] == saved["plan_id"]
    assert fetched["destination"] == "Denver"
