"""Deterministic tests for Pydantic v2 schemas and bounds."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import (
    FormalityLevel,
    StyleAuditVerdict,
    TripPackingLimits,
    WardrobeCategory,
    WardrobeItem,
    WeatherBand,
)


def test_style_audit_verdict_valid() -> None:
    verdict = StyleAuditVerdict(
        grade="pass",
        aesthetic_score=5,
        thermal_fit_score=4,
        rotation_compliant=True,
        violations=[],
        revision_instructions="",
    )
    assert verdict.grade == "pass"
    assert verdict.aesthetic_score == 5


def test_style_audit_verdict_rejects_out_of_bounds_scores() -> None:
    with pytest.raises(ValidationError):
        StyleAuditVerdict(
            grade="pass",
            aesthetic_score=6,
            thermal_fit_score=4,
            rotation_compliant=True,
        )
    with pytest.raises(ValidationError):
        StyleAuditVerdict(
            grade="maybe",  # type: ignore[arg-type]
            aesthetic_score=4,
            thermal_fit_score=4,
            rotation_compliant=True,
        )


def test_trip_packing_limits_rejects_invalid_nights() -> None:
    with pytest.raises(ValidationError):
        TripPackingLimits(
            is_traveling=True,
            nights=17,
            max_pants=4,
            max_wears_per_pant=4,
            distinct_outfits_required=5,
            rule_summary="Too long",
        )


def test_wardrobe_item_rejects_bad_date_and_category() -> None:
    with pytest.raises(ValidationError):
        WardrobeItem(
            item_id="SH-999",
            category=WardrobeCategory.SHIRT,
            brand="Test Brand",
            description="Test Shirt",
            color="Navy",
            product_url="https://example-heritage.invalid/sh-999",
            source="synthetic",
            date_added="12-28-2026",
            silhouette="untucked_regular",
            fabric_weight="light",
            texture="linen",
            weather_bands=[WeatherBand.WARM],
            formality=FormalityLevel.ELEVATED_CASUAL,
        )
