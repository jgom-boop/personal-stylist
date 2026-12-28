"""Dual-backend WardrobeStore (SQLite local/CI + Firestore GCP/Argolis)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import DATA_DIR, get_settings
from app.observability.logging import get_logger
from app.observability.tracing import traced_span
from app.schemas import (
    DailyForecast,
    DestinationWeatherForecast,
    WardrobeItem,
    WearLogEntry,
    WeatherBand,
)

logger = get_logger("wardrobe_store")


def classify_weather_band(high_f: int) -> tuple[WeatherBand, str]:
    """Map daily high temperature (F) to Alex Mercer's cold-running thermal band."""
    if high_f > 75:
        return (
            WeatherBand.WARM,
            "Breathable cotton or linen shirt; skip heavy wool/flannel/waxed outerwear.",
        )
    if high_f >= 65:
        return (
            WeatherBand.MIDWEIGHT,
            "Mid-weight shirt or fine knit; packable lightweight chore jacket optional.",
        )
    if high_f >= 55:
        return (
            WeatherBand.LIGHT_SWEATER,
            "Light sweater weather (Alex runs cold): merino or waffle knit plus light/medium layer.",
        )
    return (
        WeatherBand.COLD,
        "Cold weather layering: substantial flannel/knit base plus heavy wool, flannel, or waxed outerwear.",
    )


def _enrich_forecast(
    forecast: DestinationWeatherForecast,
) -> DestinationWeatherForecast:
    """Attach computed thermal band and cold-running guidance to every day."""
    enriched_days: list[DailyForecast] = []
    for day in forecast.days:
        band, guidance = classify_weather_band(day.high_f)
        enriched_days.append(
            day.model_copy(update={"weather_band": band, "thermal_guidance": guidance})
        )
    return forecast.model_copy(update={"days": enriched_days})


class WardrobeStore:
    """Repository facade supporting Firestore (GCP/Argolis) and local SQLite."""

    def __init__(
        self,
        backend: str | None = None,
        sqlite_path: str | Path | None = None,
        data_dir: Path | None = None,
        auto_seed: bool = True,
    ) -> None:
        settings = get_settings()
        self.backend = (backend or settings.wardrobe_backend).lower()
        self.data_dir = data_dir or DATA_DIR
        self.sqlite_path = Path(sqlite_path or settings.sqlite_db_path)
        self._firestore_client: Any = None

        if self.backend == "sqlite":
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_sqlite_schema()
            if auto_seed and self._is_sqlite_empty():
                self.seed_from_json()
        elif self.backend == "firestore":
            self._firestore_client = self._create_firestore_client()
        else:
            raise ValueError(
                f"Unsupported WARDROBE_BACKEND='{self.backend}'. Expected 'sqlite' or 'firestore'."
            )

    def _create_firestore_client(self) -> Any:
        from google.cloud import firestore

        settings = get_settings()
        return firestore.Client(project=settings.firestore_project or None)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.sqlite_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_sqlite_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS wardrobe_items (
                    item_id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS wear_log (
                    date TEXT NOT NULL,
                    trouser_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (date, trouser_id)
                );
                CREATE TABLE IF NOT EXISTS weather_forecasts (
                    key TEXT PRIMARY KEY,
                    destination TEXT NOT NULL,
                    season TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS styling_rules (
                    rule_index INTEGER PRIMARY KEY,
                    rule_text TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS locked_weekly_plans (
                    plan_id TEXT PRIMARY KEY,
                    week_start_date TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    locked_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def _is_sqlite_empty(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM wardrobe_items").fetchone()
            return int(row["cnt"]) == 0 if row else True

    def seed_from_json(self) -> dict[str, int]:
        """Seed wardrobe catalog, wear log, weather forecasts, and rules from JSON."""
        with traced_span("wardrobe_store.seed_from_json", {"backend": self.backend}):
            wardrobe_data = json.loads(
                (self.data_dir / "synthetic_wardrobe.json").read_text(encoding="utf-8")
            )
            wear_log_data = json.loads(
                (self.data_dir / "synthetic_wear_log.json").read_text(encoding="utf-8")
            )
            weather_data = json.loads(
                (self.data_dir / "synthetic_weather.json").read_text(encoding="utf-8")
            )

            items = [WardrobeItem.model_validate(raw) for raw in wardrobe_data["items"]]
            rules: list[str] = list(wardrobe_data["rules"])
            entries = [
                WearLogEntry.model_validate(raw) for raw in wear_log_data["entries"]
            ]
            forecasts = [
                _enrich_forecast(DestinationWeatherForecast.model_validate(raw))
                for raw in weather_data["destinations"]
            ]

            if self.backend == "sqlite":
                with self._connect() as conn:
                    conn.execute("DELETE FROM wardrobe_items")
                    conn.execute("DELETE FROM wear_log")
                    conn.execute("DELETE FROM weather_forecasts")
                    conn.execute("DELETE FROM styling_rules")

                    conn.executemany(
                        "INSERT INTO wardrobe_items (item_id, category, payload_json) VALUES (?, ?, ?)",
                        [
                            (item.item_id, item.category.value, item.model_dump_json())
                            for item in items
                        ],
                    )
                    conn.executemany(
                        "INSERT INTO wear_log (date, trouser_id, payload_json) VALUES (?, ?, ?)",
                        [
                            (entry.date, entry.trouser_id, entry.model_dump_json())
                            for entry in entries
                        ],
                    )
                    conn.executemany(
                        "INSERT INTO weather_forecasts (key, destination, season, payload_json) VALUES (?, ?, ?, ?)",
                        [
                            (
                                fc.key,
                                fc.destination.lower(),
                                fc.season.lower(),
                                fc.model_dump_json(),
                            )
                            for fc in forecasts
                        ],
                    )
                    conn.executemany(
                        "INSERT INTO styling_rules (rule_index, rule_text) VALUES (?, ?)",
                        list(enumerate(rules)),
                    )
                    conn.commit()
            else:
                db = self._firestore_client
                for item in items:
                    db.collection("wardrobe_items").document(item.item_id).set(
                        item.model_dump()
                    )
                for entry in entries:
                    db.collection("wear_log").document(entry.date).set(
                        entry.model_dump()
                    )
                for fc in forecasts:
                    db.collection("weather_forecasts").document(fc.key).set(
                        fc.model_dump()
                    )
                db.collection("styling_rules").document("active_rules").set(
                    {"rules": rules}
                )

            counts = {
                "items": len(items),
                "wear_log_entries": len(entries),
                "weather_forecasts": len(forecasts),
                "rules": len(rules),
            }
            logger.info(
                "Seeded WardrobeStore (%s): %s",
                self.backend,
                counts,
                extra={"status": "seeded"},
            )
            return counts

    def list_items(self) -> list[WardrobeItem]:
        """Return all wardrobe items ordered by item_id."""
        with traced_span("wardrobe_store.list_items", {"backend": self.backend}):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    rows = conn.execute(
                        "SELECT payload_json FROM wardrobe_items ORDER BY item_id"
                    ).fetchall()
                return [
                    WardrobeItem.model_validate_json(str(row["payload_json"]))
                    for row in rows
                ]
            docs = self._firestore_client.collection("wardrobe_items").stream()
            items = [WardrobeItem.model_validate(doc.to_dict()) for doc in docs]
            return sorted(items, key=lambda x: x.item_id)

    def get_item(self, item_id: str) -> WardrobeItem | None:
        """Fetch a single wardrobe item by ID (case-insensitive)."""
        normalized = item_id.strip().upper()
        with traced_span(
            "wardrobe_store.get_item",
            {"backend": self.backend, "item_id": normalized},
        ):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    row = conn.execute(
                        "SELECT payload_json FROM wardrobe_items WHERE item_id = ?",
                        (normalized,),
                    ).fetchone()
                return (
                    WardrobeItem.model_validate_json(str(row["payload_json"]))
                    if row
                    else None
                )
            doc = (
                self._firestore_client.collection("wardrobe_items")
                .document(normalized)
                .get()
            )
            if not doc.exists:
                return None
            return WardrobeItem.model_validate(doc.to_dict())

    def get_wear_log(self) -> list[WearLogEntry]:
        """Return the chronological wear log ordered ascending by date."""
        with traced_span("wardrobe_store.get_wear_log", {"backend": self.backend}):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    rows = conn.execute(
                        "SELECT payload_json FROM wear_log ORDER BY date ASC"
                    ).fetchall()
                return [
                    WearLogEntry.model_validate_json(str(row["payload_json"]))
                    for row in rows
                ]
            docs = self._firestore_client.collection("wear_log").stream()
            entries = [WearLogEntry.model_validate(doc.to_dict()) for doc in docs]
            return sorted(entries, key=lambda x: x.date)

    def get_last_worn_date(
        self,
        item_id: str,
        before_date: str | None = None,
    ) -> str | None:
        """Return the most recent wear date (YYYY-MM-DD) for an item ID."""
        normalized = item_id.strip().upper()
        entries = self.get_wear_log()
        matching_dates: list[str] = []
        for entry in entries:
            if before_date and entry.date >= before_date:
                continue
            worn_ids = {
                entry.trouser_id.upper(),
                entry.top_id.upper(),
                entry.footwear_id.upper(),
            }
            if entry.outerwear_id:
                worn_ids.add(entry.outerwear_id.upper())
            if normalized in worn_ids:
                matching_dates.append(entry.date)
        return max(matching_dates) if matching_dates else None

    def get_most_recent_trouser(
        self, before_date: str | None = None
    ) -> tuple[str, str] | None:
        """Return ``(trouser_id, date)`` for the most recently logged workday."""
        entries = [
            e for e in self.get_wear_log() if not before_date or e.date < before_date
        ]
        if not entries:
            return None
        latest = max(entries, key=lambda e: e.date)
        return (latest.trouser_id.upper(), latest.date)

    def list_weather_forecasts(self) -> list[DestinationWeatherForecast]:
        """Return all deterministic destination forecasts."""
        with traced_span(
            "wardrobe_store.list_weather_forecasts", {"backend": self.backend}
        ):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    rows = conn.execute(
                        "SELECT payload_json FROM weather_forecasts ORDER BY key"
                    ).fetchall()
                return [
                    _enrich_forecast(
                        DestinationWeatherForecast.model_validate_json(
                            str(row["payload_json"])
                        )
                    )
                    for row in rows
                ]
            docs = self._firestore_client.collection("weather_forecasts").stream()
            return [
                _enrich_forecast(
                    DestinationWeatherForecast.model_validate(doc.to_dict())
                )
                for doc in docs
            ]

    def get_weather_forecast(
        self,
        destination: str,
        season: str = "",
    ) -> DestinationWeatherForecast | None:
        """Look up a destination forecast by city and optional season/context."""
        dest_norm = destination.strip().lower()
        season_norm = season.strip().lower()

        forecasts = self.list_weather_forecasts()
        with traced_span(
            "wardrobe_store.get_weather_forecast",
            {"destination": dest_norm, "season": season_norm},
        ):
            # Exact match on key
            for fc in forecasts:
                if dest_norm == fc.key.lower():
                    return fc

            # Alias resolution for common phrasings
            if dest_norm in ("home", "denver, co", "denver home"):
                dest_norm = "denver"
            elif dest_norm in ("nyc", "new york city", "new york, ny"):
                dest_norm = "new york"
            elif dest_norm in ("sj", "san jose, ca"):
                dest_norm = "san jose"
            elif dest_norm in ("cdmx", "mexico city, mx"):
                dest_norm = "mexico city"
            elif dest_norm in ("lisbon, portugal",):
                dest_norm = "lisbon"

            candidates = [
                fc
                for fc in forecasts
                if fc.destination.lower() == dest_norm
                or dest_norm in fc.destination.lower()
                or dest_norm in fc.description.lower()
            ]
            if not candidates:
                return None
            if season_norm:
                for fc in candidates:
                    if (
                        season_norm in fc.season.lower()
                        or season_norm in fc.key.lower()
                        or season_norm in fc.context.value.lower()
                        or season_norm in fc.description.lower()
                    ):
                        return fc
            return candidates[0]

    def get_rules(self) -> list[str]:
        """Return active styling constitution rules stored in the database."""
        with traced_span("wardrobe_store.get_rules", {"backend": self.backend}):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    rows = conn.execute(
                        "SELECT rule_text FROM styling_rules ORDER BY rule_index"
                    ).fetchall()
                return [str(row["rule_text"]) for row in rows]
            doc = (
                self._firestore_client.collection("styling_rules")
                .document("active_rules")
                .get()
            )
            if not doc.exists:
                return []
            data = doc.to_dict() or {}
            return list(data.get("rules", []))

    def save_locked_plan(
        self,
        plan_id: str,
        week_start_date: str,
        destination: str,
        plan_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Persist a HITL-approved locked weekly outfit plan."""
        locked_at = datetime.now(tz=UTC).isoformat()
        record = {
            "plan_id": plan_id,
            "week_start_date": week_start_date,
            "destination": destination,
            "plan_data": plan_data,
            "locked_at": locked_at,
        }
        with traced_span(
            "wardrobe_store.save_locked_plan",
            {"backend": self.backend, "plan_id": plan_id},
        ):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO locked_weekly_plans
                            (plan_id, week_start_date, destination, payload_json, locked_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            plan_id,
                            week_start_date,
                            destination,
                            json.dumps(record),
                            locked_at,
                        ),
                    )
                    conn.commit()
            else:
                self._firestore_client.collection("locked_weekly_plans").document(
                    plan_id
                ).set(record)
        return record

    def get_locked_plan(self, plan_id: str) -> dict[str, Any] | None:
        """Retrieve a previously locked weekly plan by plan_id."""
        with traced_span(
            "wardrobe_store.get_locked_plan",
            {"backend": self.backend, "plan_id": plan_id},
        ):
            if self.backend == "sqlite":
                with self._connect() as conn:
                    row = conn.execute(
                        "SELECT payload_json FROM locked_weekly_plans WHERE plan_id = ?",
                        (plan_id,),
                    ).fetchone()
                return json.loads(str(row["payload_json"])) if row else None
            doc = (
                self._firestore_client.collection("locked_weekly_plans")
                .document(plan_id)
                .get()
            )
            return doc.to_dict() if doc.exists else None


_STORE_INSTANCE: WardrobeStore | None = None


def get_wardrobe_store() -> WardrobeStore:
    """Return the process-wide WardrobeStore singleton."""
    global _STORE_INSTANCE
    if _STORE_INSTANCE is None:
        _STORE_INSTANCE = WardrobeStore()
    return _STORE_INSTANCE


def reset_wardrobe_store(store: WardrobeStore | None = None) -> None:
    """Replace or clear the process-wide WardrobeStore singleton (for testing)."""
    global _STORE_INSTANCE
    _STORE_INSTANCE = store
