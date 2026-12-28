"""Seed Firestore (or SQLite) with the synthetic wardrobe, wear log, and weather data."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.observability.logging import get_logger  # noqa: E402
from app.storage.wardrobe_store import WardrobeStore  # noqa: E402

logger = get_logger("seed_firestore")


def main() -> int:
    backend = os.environ.get("WARDROBE_BACKEND", "firestore")
    store = WardrobeStore(backend=backend, auto_seed=False)
    counts = store.seed_from_json()
    logger.info(
        "Completed seeding backend '%s' with counts=%s",
        backend,
        counts,
        extra={"status": "success"},
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
