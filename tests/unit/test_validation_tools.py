"""Deterministic tests for every styling, cooldown, thermal, and packing rule."""

from __future__ import annotations

import copy
import json
from typing import Any

from app.storage.wardrobe_store import WardrobeStore
from app.tools.validation_tools import (
    evaluate_outfit_plan_rules,
    validate_outfit_plan_compliance,
)


def _valid_denver_home_plan() -> dict[str, Any]:
    rationale = {
        "why_it_works": "Balanced heritage textures with matching straight-leg boot silhouette.",
        "weather_fit": "Warm heavy layers calibrated for Alex running cold in Denver winter.",
        "context_fit": "Elevated casual workwear suitable for client consulting sessions.",
    }
    return {
        "destination": "Denver",
        "season": "home",
        "is_traveling": False,
        "nights": 0,
        "days": [
            {
                "day_name": "Monday",
                "date": "2026-12-28",
                "trouser_id": "PT-003",
                "top_layer_id": "SH-004",
                "secondary_top_id": None,
                "outerwear_id": "OW-001",
                "outerwear_note": "Waxed canvas field jacket",
                "footwear_id": "FW-001",
                "accessories_id": "AC-003",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
            {
                "day_name": "Tuesday",
                "date": "2026-12-29",
                "trouser_id": "PT-004",
                "top_layer_id": "SW-004",
                "secondary_top_id": None,
                "outerwear_id": "OW-003",
                "outerwear_note": "Wool-blend chore overshirt",
                "footwear_id": "FW-003",
                "accessories_id": "AC-004",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
            {
                "day_name": "Wednesday",
                "date": "2026-12-30",
                "trouser_id": "PT-005",
                "top_layer_id": "SW-003",
                "secondary_top_id": None,
                "outerwear_id": "OW-002",
                "outerwear_note": "Moleskin French chore coat",
                "footwear_id": "FW-003",
                "accessories_id": "AC-003",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
            {
                "day_name": "Thursday",
                "date": "2026-12-31",
                "trouser_id": "PT-003",
                "top_layer_id": "SH-006",
                "secondary_top_id": None,
                "outerwear_id": "OW-001",
                "outerwear_note": "Waxed canvas field jacket",
                "footwear_id": "FW-002",
                "accessories_id": "AC-004",
                "belt_id": "AC-002",
                "rationale": rationale,
            },
            {
                "day_name": "Friday",
                "date": "2027-01-01",
                "trouser_id": "PT-005",
                "top_layer_id": "SW-005",
                "secondary_top_id": None,
                "outerwear_id": "OW-003",
                "outerwear_note": "Wool-blend chore overshirt",
                "footwear_id": "FW-001",
                "accessories_id": "AC-003",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
        ],
    }


def _valid_lisbon_trip_plan() -> dict[str, Any]:
    rationale = {
        "why_it_works": "Breathable summer heritage fabrics with crisp tonal palette.",
        "weather_fit": "Open-weave linen and cotton-linen keep cool above 75F.",
        "context_fit": "Relaxed leisure ensembles ideal for walking Lisbon.",
    }
    return {
        "destination": "Lisbon",
        "season": "summer",
        "is_traveling": True,
        "nights": 10,
        "days": [
            {
                "day_name": "Monday",
                "date": "2026-12-28",
                "trouser_id": "PT-006",
                "top_layer_id": "SH-003",
                "secondary_top_id": None,
                "outerwear_id": None,
                "outerwear_note": "None (warm weather)",
                "footwear_id": "FW-004",
                "accessories_id": "AC-003",
                "belt_id": "AC-002",
                "rationale": rationale,
            },
            {
                "day_name": "Tuesday",
                "date": "2026-12-29",
                "trouser_id": "PT-003",
                "top_layer_id": "SH-007",
                "secondary_top_id": None,
                "outerwear_id": None,
                "outerwear_note": "None (warm weather)",
                "footwear_id": "FW-005",
                "accessories_id": "AC-003",
                "belt_id": "AC-002",
                "rationale": rationale,
            },
            {
                "day_name": "Wednesday",
                "date": "2026-12-30",
                "trouser_id": "PT-006",
                "top_layer_id": "SH-005",
                "secondary_top_id": None,
                "outerwear_id": "OW-004",
                "outerwear_note": "Optional evening breeze layer",
                "footwear_id": "FW-004",
                "accessories_id": "AC-003",
                "belt_id": "AC-002",
                "rationale": rationale,
            },
            {
                "day_name": "Thursday",
                "date": "2026-12-31",
                "trouser_id": "PT-003",
                "top_layer_id": "SH-009",
                "secondary_top_id": None,
                "outerwear_id": None,
                "outerwear_note": "None (warm weather)",
                "footwear_id": "FW-005",
                "accessories_id": "AC-003",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
            {
                "day_name": "Friday",
                "date": "2027-01-01",
                "trouser_id": "PT-006",
                "top_layer_id": "SH-003",
                "secondary_top_id": None,
                "outerwear_id": None,
                "outerwear_note": "None (warm weather)",
                "footwear_id": "FW-005",
                "accessories_id": "AC-003",
                "belt_id": "AC-001",
                "rationale": rationale,
            },
        ],
    }


def test_compliant_denver_home_week_and_tool_wrapper(
    isolated_store: WardrobeStore,
) -> None:
    plan = _valid_denver_home_plan()
    report = evaluate_outfit_plan_rules(plan, store=isolated_store)
    assert report.compliant is True, report.violations
    assert report.distinct_outfits_count == 5

    res = validate_outfit_plan_compliance(json.dumps(plan), "2026-12-28")
    assert res["status"] == "success"
    assert res["report"]["compliant"] is True


def test_compliant_lisbon_trip_capsule(isolated_store: WardrobeStore) -> None:
    plan = _valid_lisbon_trip_plan()
    report = evaluate_outfit_plan_rules(plan, store=isolated_store)
    assert report.compliant is True, report.violations


def test_detects_consecutive_trouser_and_monday_repeat(
    isolated_store: WardrobeStore,
) -> None:
    plan = _valid_denver_home_plan()
    plan["days"][0]["trouser_id"] = "PT-001"  # matches Friday Dec 25 log
    plan["days"][2]["trouser_id"] = "PT-004"  # repeats Tuesday
    codes = {
        v.rule_code for v in evaluate_outfit_plan_rules(plan, isolated_store).violations
    }
    assert "CONSECUTIVE_TROUSER_REPEAT" in codes
    assert "TROUSER_COOLDOWN_VIOLATION" in codes


def test_detects_top_cooldown_and_honors_override(
    isolated_store: WardrobeStore,
) -> None:
    plan = _valid_denver_home_plan()
    plan["days"][0]["top_layer_id"] = "SH-001"  # inside 28-day cooldown

    report_blocked = evaluate_outfit_plan_rules(plan, isolated_store)
    assert "TOP_COOLDOWN_VIOLATION" in {v.rule_code for v in report_blocked.violations}

    report_override = evaluate_outfit_plan_rules(
        plan, isolated_store, approved_overrides=["SH-001"]
    )
    assert "TOP_COOLDOWN_VIOLATION" not in {
        v.rule_code for v in report_override.violations
    }


def test_detects_crewneck_over_button_down_and_moleskin_clash(
    isolated_store: WardrobeStore,
) -> None:
    plan = _valid_denver_home_plan()
    plan["days"][0]["top_layer_id"] = "SH-008"  # button_down collar
    plan["days"][0]["secondary_top_id"] = "SW-005"  # crewneck sweater
    plan["days"][1]["trouser_id"] = "PT-004"  # moleskin trouser
    plan["days"][1]["outerwear_id"] = "OW-002"  # moleskin chore coat

    codes = {
        v.rule_code for v in evaluate_outfit_plan_rules(plan, isolated_store).violations
    }
    assert "CREWNECK_OVER_BUTTONDOWN_CLASH" in codes
    assert "TEXTURAL_REDUNDANCY" in codes


def test_detects_silhouette_footwear_mismatch(isolated_store: WardrobeStore) -> None:
    plan = _valid_denver_home_plan()
    plan["days"][0]["trouser_id"] = "PT-006"  # slim_taper
    plan["days"][0]["footwear_id"] = "FW-001"  # boots
    plan["days"][2]["trouser_id"] = "PT-005"  # straight_leg
    plan["days"][2]["footwear_id"] = "FW-004"  # low_profile_sneakers

    violations = evaluate_outfit_plan_rules(plan, isolated_store).violations
    mismatches = [
        v for v in violations if v.rule_code == "SILHOUETTE_FOOTWEAR_MISMATCH"
    ]
    assert len(mismatches) == 2


def test_detects_thermal_mismatch_cold_and_warm(isolated_store: WardrobeStore) -> None:
    cold_plan = _valid_denver_home_plan()
    cold_plan["days"][0]["outerwear_id"] = "OW-004"  # light jacket in 46F
    assert "THERMAL_MISMATCH_COLD" in {
        v.rule_code
        for v in evaluate_outfit_plan_rules(cold_plan, isolated_store).violations
    }

    warm_plan = _valid_lisbon_trip_plan()
    warm_plan["days"][0]["outerwear_id"] = "OW-001"  # waxed jacket in 81F
    warm_plan["days"][0]["top_layer_id"] = "SH-004"  # heavy flannel in 81F
    assert "THERMAL_MISMATCH_WARM" in {
        v.rule_code
        for v in evaluate_outfit_plan_rules(warm_plan, isolated_store).violations
    }


def test_detects_packing_matrix_and_prohibited_terms(
    isolated_store: WardrobeStore,
) -> None:
    trip = _valid_lisbon_trip_plan()
    trip["nights"] = 3
    trip["days"][0]["trouser_id"] = "PT-003"
    trip["days"][1]["trouser_id"] = "PT-004"
    trip["days"][2]["trouser_id"] = "PT-005"
    trip["days"][3]["trouser_id"] = "PT-006"  # 4th distinct pant on 3-night trip
    trip["days"][0]["rationale"]["context_fit"] = (
        "Great alternative to a black-tie tuxedo."
    )

    codes = {
        v.rule_code for v in evaluate_outfit_plan_rules(trip, isolated_store).violations
    }
    assert "PACKING_MAX_PANTS_EXCEEDED" in codes
    assert "PROHIBITED_ATTIRE_OR_SCOPE" in codes


def test_invalid_json_returns_guided_error(isolated_store: WardrobeStore) -> None:
    _ = isolated_store
    res = validate_outfit_plan_compliance("{bad json", "2026-12-28")
    assert res["status"] == "error"
    assert res["error_code"] == "INVALID_PLAN_JSON"


def test_detects_duplicate_outfit(isolated_store: WardrobeStore) -> None:
    plan = copy.deepcopy(_valid_denver_home_plan())
    plan["days"][3]["top_layer_id"] = plan["days"][0]["top_layer_id"]
    plan["days"][3]["outerwear_id"] = plan["days"][0]["outerwear_id"]
    plan["days"][3]["footwear_id"] = plan["days"][0]["footwear_id"]
    plan["days"][3]["belt_id"] = plan["days"][0]["belt_id"]
    assert "DUPLICATE_OUTFIT" in {
        v.rule_code for v in evaluate_outfit_plan_rules(plan, isolated_store).violations
    }
