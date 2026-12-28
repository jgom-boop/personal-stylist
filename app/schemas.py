"""Pydantic v2 schemas for Personal Stylist Concierge Agent."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class WardrobeCategory(StrEnum):
    """Canonical wardrobe item categories."""

    SHIRT = "shirt"
    SWEATER = "sweater"
    PANTS = "pants"
    OUTERWEAR = "outerwear"
    SHOES = "shoes"
    ACCESSORY = "accessory"


class WeatherBand(StrEnum):
    """Thermal calibration bands for Alex Mercer (runs cold)."""

    COLD = "<55F"
    LIGHT_SWEATER = "55-65F"
    MIDWEIGHT = "65-75F"
    WARM = ">75F"


class FormalityLevel(StrEnum):
    """Allowed heritage menswear formality levels."""

    WORKWEAR = "workwear"
    ELEVATED_CASUAL = "elevated_casual"
    UNSTRUCTURED_TAILORING = "unstructured_tailoring"


class TripContext(StrEnum):
    """Supported User Journey 1 planning contexts."""

    HOME = "home"
    WORK_TRIP = "work_trip"
    LEISURE_TRIP = "leisure_trip"


class WardrobeItem(BaseModel):
    """A single wardrobe item combining catalog columns and styling metadata."""

    item_id: str = Field(..., min_length=4, max_length=16)
    category: WardrobeCategory
    brand: str = Field(..., min_length=1, max_length=80)
    description: str = Field(..., min_length=2, max_length=160)
    color: str = Field(..., min_length=1, max_length=60)
    product_url: str = Field(..., min_length=1, max_length=240)
    source: str = Field(..., min_length=1, max_length=60)
    date_added: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    silhouette: str = Field(..., min_length=1, max_length=60)
    fabric_weight: Literal["light", "medium", "heavy"]
    texture: str = Field(..., min_length=1, max_length=60)
    weather_bands: list[WeatherBand] = Field(..., min_length=1)
    formality: FormalityLevel
    collar_type: Literal["button_down", "camp", "point", "band"] | None = None
    neckline: Literal["crewneck", "v_neck", "cardigan", "shawl"] | None = None
    footwear_profile: (
        Literal["boots", "low_profile_sneakers", "casual_loafers"] | None
    ) = None
    accessory_type: Literal["belt", "watch", "headwear"] | None = None


class WearLogEntry(BaseModel):
    """A single logged workday outfit (9-column catalog schema)."""

    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    city: str = Field(..., min_length=1, max_length=60)
    weather: str = Field(..., min_length=1, max_length=80)
    trouser_id: str = Field(..., min_length=4, max_length=16)
    trouser: str = Field(..., min_length=1, max_length=160)
    top_id: str = Field(..., min_length=4, max_length=16)
    top_layer: str = Field(..., min_length=1, max_length=160)
    outerwear_id: str | None = None
    outerwear: str = Field(default="None", max_length=160)
    footwear_id: str = Field(..., min_length=4, max_length=16)
    footwear: str = Field(..., min_length=1, max_length=160)
    headwear_accents: str = Field(default="None", max_length=160)
    belt_timepiece: str = Field(..., min_length=1, max_length=160)


class DailyForecast(BaseModel):
    """Deterministic single-day forecast with computed thermal band."""

    day_name: Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    high_f: int = Field(..., ge=-40, le=130)
    low_f: int = Field(..., ge=-50, le=110)
    condition: str = Field(..., min_length=1, max_length=80)
    precipitation_chance_pct: int = Field(default=0, ge=0, le=100)
    weather_band: WeatherBand | None = None
    thermal_guidance: str = ""


class DestinationWeatherForecast(BaseModel):
    """Five-day deterministic destination forecast."""

    key: str = Field(..., min_length=1, max_length=60)
    destination: str = Field(..., min_length=1, max_length=60)
    season: str = Field(..., min_length=1, max_length=40)
    context: TripContext
    description: str = Field(..., min_length=1, max_length=160)
    days: list[DailyForecast] = Field(..., min_length=5, max_length=5)


class TripPackingLimits(BaseModel):
    """Validated trouser packing constraints for home week or travel capsule."""

    is_traveling: bool
    nights: int = Field(..., ge=0, le=16)
    max_pants: int = Field(..., ge=1, le=5)
    max_wears_per_pant: int = Field(..., ge=1, le=4)
    distinct_outfits_required: int = Field(..., ge=1, le=17)
    rule_summary: str


class OutfitRationale(BaseModel):
    """Structured styling rationale required for every day."""

    why_it_works: str = Field(..., min_length=5, max_length=400)
    weather_fit: str = Field(..., min_length=5, max_length=300)
    context_fit: str = Field(..., min_length=5, max_length=300)


class DailyOutfit(BaseModel):
    """Six-part daily heritage menswear ensemble plus rationale."""

    day_name: Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    trouser_id: str = Field(..., min_length=4, max_length=16)
    top_layer_id: str = Field(..., min_length=4, max_length=16)
    secondary_top_id: str | None = None
    outerwear_id: str | None = None
    outerwear_note: str = Field(default="None (warm weather)", max_length=120)
    footwear_id: str = Field(..., min_length=4, max_length=16)
    accessories_id: str = Field(..., min_length=4, max_length=16)
    belt_id: str = Field(..., min_length=4, max_length=16)
    rationale: OutfitRationale


class WeeklyOutfitPlan(BaseModel):
    """Complete Monday-Friday outfit plan emitted by outfit_composer."""

    destination: str = Field(..., min_length=1, max_length=60)
    season: str = Field(default="home", max_length=40)
    is_traveling: bool = False
    nights: int = Field(default=0, ge=0, le=16)
    days: list[DailyOutfit] = Field(..., min_length=5, max_length=5)


class RuleViolation(BaseModel):
    """Single deterministic policy violation discovered by rule checker."""

    rule_code: str = Field(..., min_length=2, max_length=60)
    severity: Literal["error", "warning"] = "error"
    day: str = Field(default="week", max_length=20)
    item_id: str | None = None
    message: str = Field(..., min_length=5, max_length=400)
    remediation: str = Field(..., min_length=5, max_length=300)


class PlanValidationReport(BaseModel):
    """Aggregated deterministic audit result written to session state."""

    compliant: bool
    checked_rules_count: int = Field(..., ge=1)
    distinct_pants_used: int = Field(..., ge=0, le=5)
    distinct_outfits_count: int = Field(..., ge=0, le=5)
    violations: list[RuleViolation] = Field(default_factory=list)
    summary: str


class StyleAuditVerdict(BaseModel):
    """Structured output schema for style_policy_critic (Flash)."""

    grade: Literal["pass", "fail"]
    aesthetic_score: int = Field(..., ge=1, le=5)
    thermal_fit_score: int = Field(..., ge=1, le=5)
    rotation_compliant: bool
    violations: list[str] = Field(default_factory=list)
    revision_instructions: str = Field(default="", max_length=1000)


class ToolErrorResponse(BaseModel):
    """Guided error response returned by tools on expected failures."""

    status: Literal["error"] = "error"
    error_code: str = Field(..., min_length=2, max_length=60)
    error_message: str = Field(..., min_length=5, max_length=400)
    recovery_action: str = Field(..., min_length=5, max_length=300)
