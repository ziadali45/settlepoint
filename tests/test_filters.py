"""Tertiary filter performance, backwash and capacity."""

from __future__ import annotations

import pytest

from settlepoint import filters
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def unit(store: Store, plant: dict[str, object]) -> Store:
    filters.create_filter(store, ACTOR, "F1", "NORTH", "Filter 1", 100.0)
    return store


def test_rate_and_removal(unit: Store) -> None:
    day = filters.record_reading(
        unit,
        ACTOR,
        "F1",
        "2026-03-01",
        12000.0,
        influent_tss_mg_l=30.0,
        effluent_tss_mg_l=6.0,
        headloss_m=1.2,
    )
    assert day["filtration_rate_m_h"] == pytest.approx(5.0)
    assert day["tss_removal_pct"] == pytest.approx(80.0)
    assert day["performing"] is True


def test_problem_day_and_summary(unit: Store) -> None:
    filters.record_reading(
        unit,
        ACTOR,
        "F1",
        "2026-03-01",
        12000.0,
        influent_tss_mg_l=30.0,
        effluent_tss_mg_l=6.0,
        headloss_m=1.2,
    )
    bad = filters.record_reading(
        unit,
        ACTOR,
        "F1",
        "2026-03-02",
        30000.0,
        influent_tss_mg_l=40.0,
        effluent_tss_mg_l=18.0,
        headloss_m=3.1,
    )
    assert bad["performing"] is False
    assert "filtration_rate_high" in bad["problems"]
    assert "headloss_high_backwash_due" in bad["problems"]
    assert "effluent_tss_above_target" in bad["problems"]
    wash = filters.record_backwash(
        unit,
        ACTOR,
        "BW1",
        "F1",
        "2026-03-02T18:00:00Z",
        20.0,
        300.0,
        headloss_before_m=3.1,
        headloss_after_m=0.6,
    )
    assert wash["headloss_recovery_pct"] == pytest.approx(80.6, abs=0.1)
    summary = filters.filter_summary(unit, "F1")
    assert summary["days"] == 2
    assert summary["treated_m3"] == pytest.approx(42000.0)
    assert summary["backwash_water_pct"] == pytest.approx(0.7, abs=0.1)
    assert summary["headloss_days"] == ["2026-03-02"]
    assert filters.filter_trend(unit, "F1")["months"][0]["month"] == "2026-03"


def test_backwash_cannot_raise_headloss(unit: Store) -> None:
    with pytest.raises(DomainError):
        filters.record_backwash(
            unit,
            ACTOR,
            "BW1",
            "F1",
            "2026-03-02T18:00:00Z",
            20.0,
            300.0,
            headloss_before_m=1.0,
            headloss_after_m=2.0,
        )


def test_capacity_and_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok("filter", "add", "F1", "--plant", "NORTH", "Filter 1", "--media-area-m2", "100")
    day = cli_ok(
        "filter",
        "record",
        "F1",
        "--on-date",
        "2026-03-01",
        "--flow-m3d",
        "12000",
        "--influent-tss-mg-l",
        "30",
        "--effluent-tss-mg-l",
        "6",
    )
    assert day["tss_removal_pct"] == 80.0
    assert cli_ok("filter", "show", "F1")["latest_filtration_rate_m_h"] == 5.0
    assert cli_ok("filter", "list", "--plant", "NORTH")
    assert cli_ok("filter", "readings", "F1")
    wash = cli_ok(
        "filter",
        "backwash",
        "BW1",
        "F1",
        "--washed-at",
        "2026-03-01T18:00:00Z",
        "--duration-min",
        "20",
        "--water-used-m3",
        "300",
    )
    assert wash["code"] == "BW1"
    assert cli_ok("filter", "backwashes", "F1")
    code, summary = cli("filter", "summary", "F1")
    assert code == 0
    assert summary["days"] == 1
    assert cli_ok("filter", "trend", "F1")["months"]
    capacity = cli_ok("filter", "capacity", "--plant", "NORTH", "--peak-flow-m3d", "20000")
    assert capacity["hydraulic_capacity_m3d"] == 24000.0
    assert capacity["covers_peak"] is True
    assert cli_ok("filter", "status", "F1", "standby")["status"] == "standby"
