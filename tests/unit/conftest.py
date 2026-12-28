"""Shared pytest fixtures for deterministic unit tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from app.storage.wardrobe_store import WardrobeStore, reset_wardrobe_store


@pytest.fixture
def isolated_store(tmp_path: Path) -> Iterator[WardrobeStore]:
    """Provide a fresh seeded SQLite WardrobeStore isolated per test."""
    db_path = tmp_path / "test_wardrobe.sqlite3"
    store = WardrobeStore(backend="sqlite", sqlite_path=db_path, auto_seed=True)
    reset_wardrobe_store(store)
    try:
        yield store
    finally:
        reset_wardrobe_store(None)
