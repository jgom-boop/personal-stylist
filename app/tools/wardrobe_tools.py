"""Wardrobe inventory query and wear-log cooldown inspection tools."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.observability.tracing import traced_span
from app.schemas import ToolErrorResponse, WardrobeCategory, WeatherBand
from app.storage.wardrobe_store import get_wardrobe_store

TOP_COOLDOWN_DAYS = 28
TROUSER_COOLDOWN_DAYS = 14


def _parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except (ValueError, AttributeError):
        return None


def _cooldown_buffer_for_category(category: WardrobeCategory) -> int:
    if category in (WardrobeCategory.SHIRT, WardrobeCategory.SWEATER):
        return TOP_COOLDOWN_DAYS
    if category == WardrobeCategory.PANTS:
        return TROUSER_COOLDOWN_DAYS
    return 0


def check_wear_cooldown_status(item_id: str, target_date: str) -> dict[str, Any]:
    """Check whether a specific wardrobe item is inside its wear-rotation cooldown.

    Use this tool whenever evaluating an anchor item requested by the user or
    verifying whether a specific shirt, sweater, or trouser is eligible on a
    target planning date. Tops require a 28-day buffer; trousers require a
    14-day buffer and can never be worn on consecutive workdays.

    Args:
        item_id: Wardrobe catalog item ID (for example ``"SH-001"`` or ``"PT-003"``).
        target_date: Planned wear date in ISO format ``YYYY-MM-DD`` (for example
            ``"2026-12-28"``).

    Returns:
        Dict with ``status: "success"``, ``item_id``, ``category``,
        ``last_worn_date``, ``days_since_last_worn``, ``required_buffer_days``,
        ``in_cooldown``, ``worn_most_recent_workday``, and
        ``earliest_eligible_date``; or a guided ``status: "error"`` dict if the
        item ID or date is invalid.
    """
    with traced_span(
        "tool.check_wear_cooldown_status",
        {"item_id": item_id, "target_date": target_date},
    ):
        parsed_target = _parse_iso_date(target_date)
        if parsed_target is None:
            return ToolErrorResponse(
                error_code="INVALID_DATE_FORMAT",
                error_message=f"Could not parse target_date='{target_date}'.",
                recovery_action="Pass target_date in ISO format YYYY-MM-DD (e.g., '2026-12-28').",
            ).model_dump()

        store = get_wardrobe_store()
        item = store.get_item(item_id)
        if item is None:
            valid_ids = [i.item_id for i in store.list_items()]
            return ToolErrorResponse(
                error_code="ITEM_NOT_FOUND",
                error_message=f"Wardrobe item '{item_id}' does not exist in catalog.",
                recovery_action=(
                    f"Use query_eligible_wardrobe_items or select a valid ID from: "
                    f"{valid_ids[:12]}... ({len(valid_ids)} total)."
                ),
            ).model_dump()

        last_worn_str = store.get_last_worn_date(
            item.item_id, before_date=parsed_target.isoformat()
        )
        required_buffer = _cooldown_buffer_for_category(item.category)
        recent_trouser = store.get_most_recent_trouser(
            before_date=parsed_target.isoformat()
        )
        worn_most_recent_workday = bool(
            item.category == WardrobeCategory.PANTS
            and recent_trouser is not None
            and recent_trouser[0] == item.item_id
        )

        days_since: int | None = None
        earliest_eligible = parsed_target.isoformat()
        in_cooldown = False

        if last_worn_str is not None:
            last_worn_dt = date.fromisoformat(last_worn_str)
            days_since = (parsed_target - last_worn_dt).days
            if required_buffer > 0 and days_since < required_buffer:
                in_cooldown = True
                earliest_eligible = (
                    last_worn_dt + timedelta(days=required_buffer)
                ).isoformat()
            else:
                earliest_eligible = parsed_target.isoformat()

        if worn_most_recent_workday:
            in_cooldown = True

        return {
            "status": "success",
            "item_id": item.item_id,
            "description": item.description,
            "category": item.category.value,
            "last_worn_date": last_worn_str,
            "days_since_last_worn": days_since,
            "required_buffer_days": required_buffer,
            "in_cooldown": in_cooldown,
            "worn_most_recent_workday": worn_most_recent_workday,
            "earliest_eligible_date": earliest_eligible,
        }


def query_eligible_wardrobe_items(
    weather_band: str,
    target_date: str,
    category: str,
) -> dict[str, Any]:
    """Query wardrobe items eligible for a given weather band, category, and date.

    Use this tool during context gathering to inspect available heritage menswear
    inventory after applying the 28-day top cooldown, 14-day trouser cooldown,
    and no-consecutive-day trouser rule.

    Args:
        weather_band: One of ``"<55F"``, ``"55-65F"``, ``"65-75F"``, ``">75F"``,
            or ``"all"`` to include items across every thermal band.
        target_date: Planning start date in ISO format ``YYYY-MM-DD`` (for example
            ``"2026-12-28"``).
        category: One of ``"shirt"``, ``"sweater"``, ``"pants"``, ``"outerwear"``,
            ``"shoes"``, ``"accessory"``, or ``"all"``.

    Returns:
        Dict with ``status: "success"``, ``eligible_items``, ``excluded_in_cooldown``,
        ``most_recent_trouser``, and summary counts; or a guided ``status: "error"``
        dict if filter arguments are invalid.
    """
    with traced_span(
        "tool.query_eligible_wardrobe_items",
        {
            "weather_band": weather_band,
            "target_date": target_date,
            "category": category,
        },
    ):
        parsed_target = _parse_iso_date(target_date)
        if parsed_target is None:
            return ToolErrorResponse(
                error_code="INVALID_DATE_FORMAT",
                error_message=f"Could not parse target_date='{target_date}'.",
                recovery_action="Pass target_date in ISO format YYYY-MM-DD (e.g., '2026-12-28').",
            ).model_dump()

        band_norm = weather_band.strip()
        valid_bands = {b.value for b in WeatherBand}
        if band_norm.lower() != "all" and band_norm not in valid_bands:
            return ToolErrorResponse(
                error_code="INVALID_WEATHER_BAND",
                error_message=f"Unsupported weather_band='{weather_band}'.",
                recovery_action=(f"Use one of {sorted(valid_bands)} or 'all'."),
            ).model_dump()

        cat_norm = category.strip().lower()
        valid_cats = {c.value for c in WardrobeCategory}
        if cat_norm != "all" and cat_norm not in valid_cats:
            return ToolErrorResponse(
                error_code="INVALID_CATEGORY",
                error_message=f"Unsupported category='{category}'.",
                recovery_action=f"Use one of {sorted(valid_cats)} or 'all'.",
            ).model_dump()

        store = get_wardrobe_store()
        all_items = store.list_items()
        recent_trouser = store.get_most_recent_trouser(
            before_date=parsed_target.isoformat()
        )

        eligible: list[dict[str, Any]] = []
        excluded: list[dict[str, Any]] = []

        for item in all_items:
            if cat_norm != "all" and item.category.value != cat_norm:
                continue
            if band_norm.lower() != "all" and band_norm not in {
                b.value for b in item.weather_bands
            }:
                continue

            status = check_wear_cooldown_status(item.item_id, parsed_target.isoformat())
            record = {
                "item_id": item.item_id,
                "category": item.category.value,
                "brand": item.brand,
                "description": item.description,
                "color": item.color,
                "silhouette": item.silhouette,
                "fabric_weight": item.fabric_weight,
                "texture": item.texture,
                "weather_bands": [b.value for b in item.weather_bands],
                "formality": item.formality.value,
                "collar_type": item.collar_type,
                "neckline": item.neckline,
                "footwear_profile": item.footwear_profile,
                "accessory_type": item.accessory_type,
                "last_worn_date": status.get("last_worn_date"),
                "days_since_last_worn": status.get("days_since_last_worn"),
                "earliest_eligible_date": status.get("earliest_eligible_date"),
            }
            if status.get("in_cooldown"):
                record["cooldown_reason"] = (
                    "worn_most_recent_workday"
                    if status.get("worn_most_recent_workday")
                    else f"inside_{status.get('required_buffer_days')}_day_buffer"
                )
                excluded.append(record)
            else:
                eligible.append(record)

        return {
            "status": "success",
            "target_date": parsed_target.isoformat(),
            "weather_band_filter": band_norm,
            "category_filter": cat_norm,
            "most_recent_trouser": (
                {"item_id": recent_trouser[0], "date": recent_trouser[1]}
                if recent_trouser
                else None
            ),
            "eligible_count": len(eligible),
            "excluded_count": len(excluded),
            "eligible_items": eligible,
            "excluded_in_cooldown": excluded,
        }
