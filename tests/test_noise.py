"""Boundary noise: period limits and background subtraction."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import noise
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    noise.record_reading(
        store,
        ACTOR,
        "N1",
        "NORTH",
        "North fence",
        "2026-03-01",
        "day",
        52.0,
        background_db=45.0,
        source="blowers",
    )
    noise.record_reading(
        store,
        ACTOR,
        "N2",
        "NORTH",
        "North fence",
        "2026-03-01",
        "night",
        48.0,
        background_db=40.0,
        source="blowers",
    )
    noise.record_reading(
        store, ACTOR, "N3", "NORTH", "South gate", "2026-03-02", "night", 43.0, background_db=41.0
    )


def test_background_subtraction() -> None:
    assert noise.plant_contribution_db(52.0, 45.0) == 51.0
    assert noise.plant_contribution_db(43.0, 41.0) == 38.7
    assert noise.plant_contribution_db(40.0, 42.0) is None
    assert noise.plant_contribution_db(40.0, None) is None


def test_record_and_exceedances(store: Store, seeded: None) -> None:
    readings = noise.list_readings(store, "NORTH")
    assert len(readings) == 3
    exceedances = noise.list_readings(store, "NORTH", exceedances_only=True)
    assert [row["code"] for row in exceedances] == ["N2"]
    assert exceedances[0]["limit_db"] == 45.0
    assert exceedances[0]["exceedance_db"] == 3.0
    with pytest.raises(DomainError, match="laeq_db"):
        noise.record_reading(store, ACTOR, "N4", "NORTH", "X", "2026-03-03", "day", 150.0)
    with pytest.raises(DomainError, match="period"):
        noise.record_reading(store, ACTOR, "N4", "NORTH", "X", "2026-03-03", "dawn", 50.0)


def test_noise_summary(store: Store, seeded: None) -> None:
    summary = noise.noise_summary(store, "NORTH")
    assert summary["readings"] == 3
    assert len(summary["exceedances"]) == 1
    assert summary["worst_location"] == "North fence"
    by_period = {row["period"]: row for row in summary["by_period"]}
    assert by_period["night"]["readings"] == 2
    assert by_period["night"]["exceedances"] == 1
    assert by_period["day"]["max_laeq_db"] == 52.0
    assert noise.noise_summary(store, "NORTH", "2027-01-01")["partial"] is True


def test_noise_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    recorded = cli_ok(
        "noise",
        "record",
        "N1",
        "--plant",
        "NORTH",
        "--location",
        "North fence",
        "--on-date",
        "2026-03-01",
        "--period",
        "day",
        "--laeq-db",
        "52",
        "--background-db",
        "45",
    )
    assert recorded["exceeds"] is False  # type: ignore[index]
    summary = cli_ok("noise", "summary", "--plant", "NORTH")
    assert summary["exceedances"] == []  # type: ignore[index]
    readings = cli_ok("noise", "list", "--plant", "NORTH")
    assert len(readings) == 1  # type: ignore[arg-type]
