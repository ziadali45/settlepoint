"""Thickener capture, polymer efficiency and CLI."""

from __future__ import annotations

import pytest

from settlepoint import thickening
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner, assert_asset_cli


@pytest.fixture()
def unit(store: Store, plant: dict[str, object]) -> Store:
    thickening.create_thickener(
        store,
        ACTOR,
        "TH1",
        "NORTH",
        "Thickener 1",
        surface_area_m2=200.0,
        max_solids_loading_kg_m2_d=60.0,
    )
    return store


def test_capture_and_polymer(unit: Store) -> None:
    day = thickening.record_reading(
        unit,
        ACTOR,
        "TH1",
        "2026-03-01",
        500.0,
        1.0,
        thickened_flow_m3d=90.0,
        thickened_solids_pct=5.5,
        supernatant_tss_mg_l=200.0,
        polymer_kg=15.0,
    )
    assert day["feed_solids_kg"] == pytest.approx(5000.0)
    assert day["thickened_solids_kg"] == pytest.approx(4950.0)
    assert day["capture_pct"] == pytest.approx(99.0)
    assert day["polymer_kg_per_tds"] == pytest.approx(3.0)
    assert day["solids_loading_kg_m2_d"] == pytest.approx(25.0)
    assert day["performing"] is True


def test_problem_day_and_summary(unit: Store) -> None:
    day = thickening.record_reading(
        unit,
        ACTOR,
        "TH1",
        "2026-03-01",
        500.0,
        1.0,
        thickened_flow_m3d=150.0,
        thickened_solids_pct=3.0,
        supernatant_tss_mg_l=900.0,
        polymer_kg=60.0,
    )
    assert day["performing"] is False
    assert "thickened_solids_below_target" in day["problems"]
    assert "supernatant_tss_high" in day["problems"]
    assert "polymer_dose_high" in day["problems"]
    summary = thickening.thickener_summary(unit, "TH1")
    assert summary["below_target_days"] == ["2026-03-01"]
    assert summary["supernatant_days"] == ["2026-03-01"]
    assert summary["polymer_kg_per_tds"] == pytest.approx(12.0)
    assert thickening.thickener_trend(unit, "TH1")["months"][0]["month"] == "2026-03"


def test_thickener_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    assert_asset_cli(
        cli,
        cli_ok,
        "thickener",
        "TH1",
        "--plant NORTH 'Thickener 1'",
        "--on-date 2026-03-01 --feed-flow-m3d 500 --feed-solids-pct 1"
        " --thickened-flow-m3d 90 --thickened-solids-pct 5.5 --polymer-kg 15",
        day_key="capture_pct",
        day_value=99.0,
        latest_key="latest_thickened_pct",
        latest_value=5.5,
    )
    assert cli_ok("thickener", "trend", "TH1")["months"]
