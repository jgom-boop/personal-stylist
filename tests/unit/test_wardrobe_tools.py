"""Deterministic tests for wardrobe inventory and cooldown tools."""

from __future__ import annotations

from app.storage.wardrobe_store import WardrobeStore
from app.tools.wardrobe_tools import (
    check_wear_cooldown_status,
    query_eligible_wardrobe_items,
)


def test_cooldown_status_recent_trouser_and_top(isolated_store: WardrobeStore) -> None:
    _ = isolated_store
    pant_recent = check_wear_cooldown_status(item_id="PT-001", target_date="2026-12-28")
    assert pant_recent["status"] == "success"
    assert pant_recent["in_cooldown"] is True
    assert pant_recent["worn_most_recent_workday"] is True
    assert pant_recent["days_since_last_worn"] == 3

    pant_eligible = check_wear_cooldown_status(
        item_id="PT-003", target_date="2026-12-28"
    )
    assert pant_eligible["status"] == "success"
    assert pant_eligible["in_cooldown"] is False
    assert pant_eligible["worn_most_recent_workday"] is False

    top_recent = check_wear_cooldown_status(item_id="SH-001", target_date="2026-12-28")
    assert top_recent["status"] == "success"
    assert top_recent["in_cooldown"] is True
    assert top_recent["required_buffer_days"] == 28

    top_eligible = check_wear_cooldown_status(
        item_id="SH-004", target_date="2026-12-28"
    )
    assert top_eligible["status"] == "success"
    assert top_eligible["in_cooldown"] is False


def test_cooldown_status_error_paths(isolated_store: WardrobeStore) -> None:
    _ = isolated_store
    missing = check_wear_cooldown_status(item_id="ZZ-999", target_date="2026-12-28")
    assert missing["status"] == "error"
    assert missing["error_code"] == "ITEM_NOT_FOUND"

    bad_date = check_wear_cooldown_status(item_id="PT-003", target_date="not-a-date")
    assert bad_date["status"] == "error"
    assert bad_date["error_code"] == "INVALID_DATE_FORMAT"


def test_query_eligible_wardrobe_items_filters_cooldowns(
    isolated_store: WardrobeStore,
) -> None:
    _ = isolated_store
    res = query_eligible_wardrobe_items(
        weather_band="all", target_date="2026-12-28", category="all"
    )
    assert res["status"] == "success"
    assert res["most_recent_trouser"]["item_id"] == "PT-001"
    excluded_ids = {i["item_id"] for i in res["excluded_in_cooldown"]}
    assert {"PT-001", "PT-002", "SH-001", "SH-002", "SW-001", "SW-002"}.issubset(
        excluded_ids
    )
    eligible_ids = {i["item_id"] for i in res["eligible_items"]}
    assert "PT-003" in eligible_ids
    assert "SH-004" in eligible_ids
    assert "PT-001" not in eligible_ids


def test_query_eligible_wardrobe_items_invalid_filters(
    isolated_store: WardrobeStore,
) -> None:
    _ = isolated_store
    bad_band = query_eligible_wardrobe_items(
        weather_band="100F", target_date="2026-12-28", category="all"
    )
    assert bad_band["status"] == "error"
    assert bad_band["error_code"] == "INVALID_WEATHER_BAND"

    bad_cat = query_eligible_wardrobe_items(
        weather_band="all", target_date="2026-12-28", category="tuxedo"
    )
    assert bad_cat["status"] == "error"
    assert bad_cat["error_code"] == "INVALID_CATEGORY"
