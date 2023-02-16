"""Shared fixtures: a fresh database and a seeded plant."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from settlepoint import plants
from settlepoint.store import Store

ACTOR = "alice"


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    with Store(tmp_path / "test.db") as db:
        yield db


@pytest.fixture()
def plant(store: Store) -> dict[str, object]:
    return plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
