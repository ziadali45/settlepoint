"""Dewatering: capture, cake solids and polymer trade-off."""

from __future__ import annotations

import pytest

from settlepoint import dewatering, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    dewatering.record_run(
        store, ACTOR, "NORTH", "2026-03-01", 10.0, 9.5, 24.0, 12.0, polymer_kg=80.0
    )
    # Poor capture, wet cake, heavy polymer.
    dewatering.record_run(
        store, ACTOR, "NORTH", "2026-03-02", 10.0, 8.0, 15.0, 16.0, polymer_kg=200.0
    )


def test_record_validation(store: Store, seeded: None) -> None:
    days = dewatering.list_runs(store, "NORTH")
    good = next(day for day in days if day["read_on"] == "2026-03-01")
    assert good["capture_pct"] == 95.0
    assert good["polymer_kg_per_tds"] == 8.0
    assert good["wet_cake_tonnes"] == pytest.approx(39.58, abs=0.01)
    assert good["performing"] is True
    bad = next(day for day in days if day["read_on"] == "2026-03-02")
    assert set(bad["problems"]) == {
        "capture_below_floor",
        "polymer_above_ceiling",
        "cake_solids_low",
    }
    with pytest.raises(DomainError, match="cannot exceed"):
        dewatering.record_run(store, ACTOR, "NORTH", "2026-03-03", 5.0, 6.0, 24.0, 8.0)
    with pytest.raises(DomainError, match="24"):
        dewatering.record_run(store, ACTOR, "NORTH", "2026-03-03", 5.0, 4.5, 24.0, 25.0)
    with pytest.raises(DomainError):
        dewatering.record_run(store, ACTOR, "NORTH", "2026-03-01", 5.0, 4.5, 24.0, 8.0)


def test_summary_trend_compare(store: Store, seeded: None) -> None:
    summary = dewatering.dewatering_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["capture_pct"] == 87.5
    assert summary["polymer_kg_per_tds"] == 14.0
    assert summary["capture_shortfall_days"] == ["2026-03-02"]
    assert summary["polymer_excess_days"] == ["2026-03-02"]
    assert summary["performing_days"] == 1
    trend = dewatering.dewatering_trend(store, "NORTH")
    assert trend["months"][0]["capture_pct"] == 87.5
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    dewatering.record_run(store, ACTOR, "SOUTH", "2026-03-01", 10.0, 9.8, 26.0, 10.0)
    compared = dewatering.compare_plants(store, "2026-03-01", "2026-03-31")
    assert compared["best_capture"] == "SOUTH"
    empty = dewatering.dewatering_summary(store, "SOUTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["capture_pct"] is None


def test_dewatering_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    payload = cli_ok(
        "dewatering",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--feed-dry-tonnes",
        "10",
        "--cake-dry-tonnes",
        "9.5",
        "--cake-solids-pct",
        "24",
        "--run-hours",
        "12",
        "--polymer-kg",
        "80",
    )
    assert payload["performing"] is True
    code, payload = cli(
        "dewatering",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--feed-dry-tonnes",
        "10",
        "--cake-dry-tonnes",
        "8",
        "--cake-solids-pct",
        "15",
        "--run-hours",
        "16",
        "--polymer-kg",
        "200",
    )
    assert code == 1
    assert payload["performing"] is False
    code, summary = cli("dewatering", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["capture_pct"] == 87.5
    assert cli_ok("dewatering", "runs", "--plant", "NORTH")
    assert cli_ok("dewatering", "trend", "--plant", "NORTH")["months"]
    code, compared = cli("dewatering", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["best_capture"] == "NORTH"
