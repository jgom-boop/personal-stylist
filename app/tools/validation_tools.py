"""Deterministic Python compliance validator for Monday-Friday outfit plans."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from typing import Any

from pydantic import ValidationError

from app.observability.tracing import traced_span
from app.schemas import (
    PlanValidationReport,
    RuleViolation,
    ToolErrorResponse,
    WardrobeCategory,
    WardrobeItem,
    WeatherBand,
    WeeklyOutfitPlan,
)
from app.storage.wardrobe_store import WardrobeStore, get_wardrobe_store
from app.tools.wardrobe_tools import TOP_COOLDOWN_DAYS, TROUSER_COOLDOWN_DAYS
from app.tools.weather_tools import calculate_trip_packing_limits

_PROHIBITED_TERMS_RE = re.compile(
    r"\b(black[\s-]tie|tuxedo|white[\s-]tie|three[\s-]piece\s+suit|"
    r"formal\s+suit|cocktail\s+dress|evening\s+gown|high\s+heels|stilettos|"
    r"pencil\s+skirt|women'?s\s+fashion|blouse)\b",
    re.I,
)

_TEXTURE_CLASH_PAIRS: set[frozenset[str]] = {
    frozenset({"moleskin"}),
    frozenset({"denim"}),
    frozenset({"waxed_canvas"}),
}


def _check_item_exists(
    catalog: dict[str, WardrobeItem],
    item_id: str | None,
    day_name: str,
    slot_name: str,
    violations: list[RuleViolation],
) -> WardrobeItem | None:
    if not item_id:
        violations.append(
            RuleViolation(
                rule_code="MISSING_OUTFIT_PART",
                day=day_name,
                message=f"Missing required outfit slot '{slot_name}' on {day_name}.",
                remediation=f"Assign a valid wardrobe item_id for '{slot_name}' on {day_name}.",
            )
        )
        return None
    item = catalog.get(item_id.strip().upper())
    if item is None:
        violations.append(
            RuleViolation(
                rule_code="UNKNOWN_ITEM_ID",
                day=day_name,
                item_id=item_id,
                message=f"Item '{item_id}' in slot '{slot_name}' on {day_name} does not exist in catalog.",
                remediation="Select an item_id present in the synthetic wardrobe catalog.",
            )
        )
    return item


def evaluate_outfit_plan_rules(
    plan_payload: dict[str, Any],
    store: WardrobeStore | None = None,
    approved_overrides: list[str] | None = None,
) -> PlanValidationReport:
    """Validate a WeeklyOutfitPlan dict against all deterministic styling rules."""
    db = store or get_wardrobe_store()
    overrides = {item_id.strip().upper() for item_id in (approved_overrides or [])}
    violations: list[RuleViolation] = []
    checked_rules = 9

    # Check prohibited attire/out-of-scope terms across serialized plan text
    raw_text = json.dumps(plan_payload)
    if match := _PROHIBITED_TERMS_RE.search(raw_text):
        violations.append(
            RuleViolation(
                rule_code="PROHIBITED_ATTIRE_OR_SCOPE",
                day="week",
                message=f"Plan contains prohibited term '{match.group(0)}'.",
                remediation=(
                    "Remove formal suits, black tie, and women's fashion references; "
                    "keep all items strictly heritage menswear."
                ),
            )
        )

    try:
        plan = WeeklyOutfitPlan.model_validate(plan_payload)
    except ValidationError as exc:
        violations.append(
            RuleViolation(
                rule_code="SCHEMA_VALIDATION_FAILED",
                day="week",
                message=f"WeeklyOutfitPlan schema validation failed: {exc.errors()[0]['msg']}",
                remediation=(
                    "Emit all 5 Monday-Friday days with 6 required parts "
                    "(trouser_id, top_layer_id, outerwear_id/note, footwear_id, "
                    "accessories_id, belt_id) and rationale fields."
                ),
            )
        )
        return PlanValidationReport(
            compliant=False,
            checked_rules_count=checked_rules,
            distinct_pants_used=0,
            distinct_outfits_count=0,
            violations=violations,
            summary="Plan failed Pydantic schema validation.",
        )

    catalog = {item.item_id.upper(): item for item in db.list_items()}
    forecast = db.get_weather_forecast(plan.destination, plan.season)
    forecast_by_day = (
        {d.day_name: d for d in forecast.days} if forecast is not None else {}
    )

    packing_res = calculate_trip_packing_limits(
        nights=plan.nights,
        is_traveling=plan.is_traveling,
    )
    limits = packing_res.get("limits", {})
    max_pants = int(limits.get("max_pants", 5))
    max_wears_per_pant = int(limits.get("max_wears_per_pant", 1))

    # Count eligible trousers available for home week edge-case math
    plan_start = date.fromisoformat(plan.days[0].date)
    eligible_trouser_count = 0
    for item in catalog.values():
        if item.category != WardrobeCategory.PANTS:
            continue
        last_str = db.get_last_worn_date(item.item_id, before_date=plan.days[0].date)
        if last_str is None:
            eligible_trouser_count += 1
        elif (plan_start - date.fromisoformat(last_str)).days >= TROUSER_COOLDOWN_DAYS:
            eligible_trouser_count += 1

    # Home week: allow max 2 non-consecutive wears only if fewer than 5 eligible pants exist
    effective_max_wears = max_wears_per_pant
    if not plan.is_traveling and eligible_trouser_count < 5:
        effective_max_wears = 2

    recent_trouser = db.get_most_recent_trouser(before_date=plan.days[0].date)
    previous_trouser_id = recent_trouser[0].upper() if recent_trouser else None

    trouser_counts: Counter[str] = Counter()
    outfit_signatures: set[tuple[str, str, str | None, str | None, str, str]] = set()

    for idx, day in enumerate(plan.days):
        day_date = date.fromisoformat(day.date)
        trouser = _check_item_exists(
            catalog, day.trouser_id, day.day_name, "trouser_id", violations
        )
        top = _check_item_exists(
            catalog, day.top_layer_id, day.day_name, "top_layer_id", violations
        )
        secondary_top: WardrobeItem | None = None
        if day.secondary_top_id:
            secondary_top = _check_item_exists(
                catalog,
                day.secondary_top_id,
                day.day_name,
                "secondary_top_id",
                violations,
            )
        footwear = _check_item_exists(
            catalog, day.footwear_id, day.day_name, "footwear_id", violations
        )
        accessory = _check_item_exists(
            catalog, day.accessories_id, day.day_name, "accessories_id", violations
        )
        belt = _check_item_exists(
            catalog, day.belt_id, day.day_name, "belt_id", violations
        )
        outerwear: WardrobeItem | None = None
        if day.outerwear_id:
            outerwear = _check_item_exists(
                catalog, day.outerwear_id, day.day_name, "outerwear_id", violations
            )

        # Verify category sanity for belt slot
        if belt and belt.accessory_type != "belt":
            violations.append(
                RuleViolation(
                    rule_code="INVALID_BELT_SLOT",
                    day=day.day_name,
                    item_id=belt.item_id,
                    message=f"Item '{belt.item_id}' in belt_id is not a belt.",
                    remediation="Use AC-001 or AC-002 for belt_id.",
                )
            )
        if accessory and accessory.category != WardrobeCategory.ACCESSORY:
            violations.append(
                RuleViolation(
                    rule_code="INVALID_ACCESSORY_SLOT",
                    day=day.day_name,
                    item_id=accessory.item_id,
                    message=f"Item '{accessory.item_id}' in accessories_id is not an accessory.",
                    remediation="Use AC-003 (watch) or AC-004 (headwear) for accessories_id.",
                )
            )

        # Consecutive-day trouser check (including Day 1 vs most recent wear-log trouser)
        if trouser:
            t_id = trouser.item_id.upper()
            trouser_counts[t_id] += 1
            if previous_trouser_id and t_id == previous_trouser_id:
                label = (
                    "the most recently logged workday"
                    if idx == 0
                    else plan.days[idx - 1].day_name
                )
                violations.append(
                    RuleViolation(
                        rule_code="CONSECUTIVE_TROUSER_REPEAT",
                        day=day.day_name,
                        item_id=t_id,
                        message=(
                            f"Trouser {t_id} on {day.day_name} repeats the trouser worn on {label}."
                        ),
                        remediation="Swap to a different eligible trouser so no trouser is worn back-to-back.",
                    )
                )
            previous_trouser_id = t_id

            # 14-day trouser cooldown check
            last_worn = db.get_last_worn_date(t_id, before_date=day.date)
            if last_worn and t_id not in overrides:
                days_since = (day_date - date.fromisoformat(last_worn)).days
                if days_since < TROUSER_COOLDOWN_DAYS:
                    violations.append(
                        RuleViolation(
                            rule_code="TROUSER_COOLDOWN_VIOLATION",
                            day=day.day_name,
                            item_id=t_id,
                            message=(
                                f"Trouser {t_id} was worn {days_since} days ago ({last_worn}), "
                                f"inside the {TROUSER_COOLDOWN_DAYS}-day buffer."
                            ),
                            remediation=(
                                f"Replace {t_id} with an eligible trouser or request HITL "
                                "cooldown override approval."
                            ),
                        )
                    )

        # 28-day top cooldown check (applies to primary and secondary tops)
        for top_item in (top, secondary_top):
            if top_item is None:
                continue
            top_id = top_item.item_id.upper()
            if top_item.category in (WardrobeCategory.SHIRT, WardrobeCategory.SWEATER):
                last_worn = db.get_last_worn_date(top_id, before_date=day.date)
                if last_worn and top_id not in overrides:
                    days_since = (day_date - date.fromisoformat(last_worn)).days
                    if days_since < TOP_COOLDOWN_DAYS:
                        violations.append(
                            RuleViolation(
                                rule_code="TOP_COOLDOWN_VIOLATION",
                                day=day.day_name,
                                item_id=top_id,
                                message=(
                                    f"Top {top_id} was worn {days_since} days ago ({last_worn}), "
                                    f"inside the {TOP_COOLDOWN_DAYS}-day buffer."
                                ),
                                remediation=(
                                    f"Replace {top_id} with an eligible top outside 28 days or "
                                    "request HITL cooldown override approval."
                                ),
                            )
                        )

        # Layering rule: NEVER crewneck sweater over button-down collar shirt
        if top and secondary_top:
            pair = (top, secondary_top)
            sweaters = [p for p in pair if p.category == WardrobeCategory.SWEATER]
            shirts = [p for p in pair if p.category == WardrobeCategory.SHIRT]
            for sw in sweaters:
                for sh in shirts:
                    if sw.neckline == "crewneck" and sh.collar_type == "button_down":
                        violations.append(
                            RuleViolation(
                                rule_code="CREWNECK_OVER_BUTTONDOWN_CLASH",
                                day=day.day_name,
                                item_id=sw.item_id,
                                message=(
                                    f"Crewneck sweater {sw.item_id} cannot be layered over "
                                    f"button-down collar shirt {sh.item_id}."
                                ),
                                remediation=(
                                    "Use a V-neck, cardigan, or shawl-collar knit over a "
                                    "button-down shirt, or pair the crewneck with a band/camp/point collar."
                                ),
                            )
                        )

        # Textural redundancy check (e.g. moleskin jacket + moleskin trousers)
        if outerwear and trouser:
            t_tex = trouser.texture.lower()
            o_tex = outerwear.texture.lower()
            if frozenset({t_tex, o_tex}) in _TEXTURE_CLASH_PAIRS:
                violations.append(
                    RuleViolation(
                        rule_code="TEXTURAL_REDUNDANCY",
                        day=day.day_name,
                        item_id=outerwear.item_id,
                        message=(
                            f"Outerwear {outerwear.item_id} ({o_tex}) clashes texturally "
                            f"with trouser {trouser.item_id} ({t_tex})."
                        ),
                        remediation="Pair contrasting textures (e.g., waxed canvas or wool overshirt with moleskin trousers).",
                    )
                )

        # Trouser cut to footwear matching rule
        if trouser and footwear:
            if (
                footwear.footwear_profile == "boots"
                and trouser.silhouette == "slim_taper"
            ):
                violations.append(
                    RuleViolation(
                        rule_code="SILHOUETTE_FOOTWEAR_MISMATCH",
                        day=day.day_name,
                        item_id=trouser.item_id,
                        message=(
                            f"Slim-taper trouser {trouser.item_id} should not be paired "
                            f"with boots ({footwear.item_id})."
                        ),
                        remediation="Pair boots with straight-leg trousers (PT-001, PT-003, PT-004, PT-005).",
                    )
                )
            elif (
                footwear.footwear_profile == "low_profile_sneakers"
                and trouser.silhouette == "straight_leg"
            ):
                violations.append(
                    RuleViolation(
                        rule_code="SILHOUETTE_FOOTWEAR_MISMATCH",
                        day=day.day_name,
                        item_id=trouser.item_id,
                        message=(
                            f"Straight-leg trouser {trouser.item_id} should not be paired "
                            f"with low-profile sneakers ({footwear.item_id})."
                        ),
                        remediation="Pair low-profile sneakers with slim-taper trousers (PT-002, PT-006).",
                    )
                )

        # Thermal calibration check (Alex runs cold!)
        day_fc = forecast_by_day.get(day.day_name)
        if day_fc and day_fc.weather_band:
            band = day_fc.weather_band
            if band == WeatherBand.COLD:
                if outerwear is None or outerwear.fabric_weight != "heavy":
                    violations.append(
                        RuleViolation(
                            rule_code="THERMAL_MISMATCH_COLD",
                            day=day.day_name,
                            item_id=outerwear.item_id if outerwear else None,
                            message=(
                                f"{day.day_name} high is {day_fc.high_f}F (<55F); Alex runs cold "
                                "and requires heavy wool, flannel, or waxed outerwear."
                            ),
                            remediation="Assign OW-001 (waxed canvas), OW-002 (moleskin), or OW-003 (wool-blend).",
                        )
                    )
            elif band == WeatherBand.WARM:
                if outerwear is not None and outerwear.fabric_weight == "heavy":
                    violations.append(
                        RuleViolation(
                            rule_code="THERMAL_MISMATCH_WARM",
                            day=day.day_name,
                            item_id=outerwear.item_id,
                            message=(
                                f"{day.day_name} high is {day_fc.high_f}F (>75F); heavy outerwear "
                                f"{outerwear.item_id} is too warm."
                            ),
                            remediation="Omit heavy outerwear or use lightweight OW-004 only for evenings.",
                        )
                    )
                if top is not None and top.fabric_weight == "heavy":
                    violations.append(
                        RuleViolation(
                            rule_code="THERMAL_MISMATCH_WARM",
                            day=day.day_name,
                            item_id=top.item_id,
                            message=(
                                f"{day.day_name} high is {day_fc.high_f}F (>75F); heavy top "
                                f"{top.item_id} is unsuitable for hot weather."
                            ),
                            remediation="Select breathable light cotton or linen shirts (SH-003, SH-005, SH-007, SH-009).",
                        )
                    )
            elif band == WeatherBand.LIGHT_SWEATER:
                has_sweater_or_heavy_layer = (
                    (top is not None and top.category == WardrobeCategory.SWEATER)
                    or (
                        secondary_top is not None
                        and secondary_top.category == WardrobeCategory.SWEATER
                    )
                    or (top is not None and top.fabric_weight == "heavy")
                    or (outerwear is not None)
                )
                if not has_sweater_or_heavy_layer:
                    violations.append(
                        RuleViolation(
                            rule_code="THERMAL_MISMATCH_COOL",
                            day=day.day_name,
                            item_id=top.item_id if top else None,
                            message=(
                                f"{day.day_name} high is {day_fc.high_f}F (55-65F); "
                                "Alex runs cold and treats 60F as light sweater weather."
                            ),
                            remediation="Add a merino/waffle knit sweater or layering piece.",
                        )
                    )

        outfit_signatures.add(
            (
                day.trouser_id.upper(),
                day.top_layer_id.upper(),
                day.secondary_top_id.upper() if day.secondary_top_id else None,
                day.outerwear_id.upper() if day.outerwear_id else None,
                day.footwear_id.upper(),
                day.belt_id.upper(),
            )
        )

    # Trip packing matrix / home week distinct outfit validation
    distinct_pants = len(trouser_counts)
    if distinct_pants > max_pants:
        violations.append(
            RuleViolation(
                rule_code="PACKING_MAX_PANTS_EXCEEDED",
                day="week",
                message=(
                    f"Plan uses {distinct_pants} distinct trousers, exceeding limit "
                    f"of {max_pants} for nights={plan.nights}, is_traveling={plan.is_traveling}."
                ),
                remediation=f"Reduce trouser selection to at most {max_pants} distinct pants.",
            )
        )

    for t_id, wear_count in trouser_counts.items():
        if wear_count > effective_max_wears:
            violations.append(
                RuleViolation(
                    rule_code="PACKING_MAX_WEARS_EXCEEDED",
                    day="week",
                    item_id=t_id,
                    message=(
                        f"Trouser {t_id} is scheduled {wear_count} times, exceeding max "
                        f"{effective_max_wears} wears per pant."
                    ),
                    remediation=f"Limit {t_id} to at most {effective_max_wears} non-consecutive wears.",
                )
            )

    if len(outfit_signatures) < 5:
        violations.append(
            RuleViolation(
                rule_code="DUPLICATE_OUTFIT",
                day="week",
                message=f"Only {len(outfit_signatures)} distinct outfits provided across 5 workdays.",
                remediation="Make every Monday-Friday outfit distinct across tops, layering, or footwear.",
            )
        )

    compliant = len(violations) == 0
    summary = (
        "All 9 deterministic styling, cooldown, thermal, and packing rules passed."
        if compliant
        else f"Found {len(violations)} deterministic rule violation(s); revise draft plan."
    )
    return PlanValidationReport(
        compliant=compliant,
        checked_rules_count=checked_rules,
        distinct_pants_used=distinct_pants,
        distinct_outfits_count=len(outfit_signatures),
        violations=violations,
        summary=summary,
    )


def validate_outfit_plan_compliance(
    plan_json: str,
    reference_date: str,
) -> dict[str, Any]:
    """Deterministically validate a Monday-Friday outfit plan JSON string.

    Use this tool to check a draft ``WeeklyOutfitPlan`` JSON payload against all
    hard policy rules: 6-part completeness, 28-day top cooldown, 14-day trouser
    cooldown, never repeating trousers on consecutive days, thermal calibration,
    layering/texture rules, silhouette-to-footwear matching, and packing limits.

    Args:
        plan_json: JSON string conforming to ``WeeklyOutfitPlan``.
        reference_date: Start date of the planning week in ``YYYY-MM-DD`` format.

    Returns:
        Dict with ``status: "success"`` and ``report`` matching
        ``PlanValidationReport``; or a guided ``status: "error"`` dict if
        ``plan_json`` cannot be parsed as JSON.
    """
    with traced_span(
        "tool.validate_outfit_plan_compliance",
        {"reference_date": reference_date},
    ):
        try:
            payload = json.loads(plan_json)
        except json.JSONDecodeError as exc:
            return ToolErrorResponse(
                error_code="INVALID_PLAN_JSON",
                error_message=f"Could not parse plan_json: {exc.msg}.",
                recovery_action="Pass a valid JSON object string matching WeeklyOutfitPlan.",
            ).model_dump()

        if not isinstance(payload, dict):
            return ToolErrorResponse(
                error_code="INVALID_PLAN_STRUCTURE",
                error_message="plan_json must decode to a JSON object.",
                recovery_action="Wrap the plan inside a JSON object with destination, season, is_traveling, nights, and days.",
            ).model_dump()

        report = evaluate_outfit_plan_rules(payload, store=get_wardrobe_store())
        return {
            "status": "success",
            "report": report.model_dump(mode="json"),
        }
