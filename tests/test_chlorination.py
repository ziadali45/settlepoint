"""Chlorination: CT credit against the stated temperature/pH model."""

from __future__ import annotations

import pytest

from settlepoint import chlorination, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    # 20 C, pH 7.5: required CT 30; residual 1.0 x 45 min = 45.
    chlorination.record_reading(
        store, ACTOR, "NORTH", "2026-03-01", 2.5, 1.0, 45.0, 20000.0, dechlor_residual_mg_l=0.05
    )
    # Cold, high pH: required CT far above 0.5 x 30 = 15.
    chlorination.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        2.0,
        0.5,
        30.0,
        18000.0,
        temperature_c=5.0,
        ph=8.5,
        dechlor_residual_mg_l=0.3,
    )


def test_required_ct_model() -> None:
    assert chlorination.required_ct(20.0, 7.5) == pytest.approx(30.0)
    assert chlorination.required_ct(10.0, 7.5) == pytest.approx(60.0)
    assert chlorination.required_ct(20.0, 8.5) > chlorination.required_ct(20.0, 6.5)


def test_record_validation(store: Store, seeded: None) -> None:
    days = chlorination.list_readings(store, "NORTH")
    assert len(days) == 2
    good = next(day for day in days if day["read_on"] == "2026-03-01")
    assert good["compliant"] is True
    assert good["achieved_ct"] == 45.0
    assert good["chlorine_demand_mg_l"] == 1.5
    assert good["chlorine_kg_per_day"] == 50.0
    bad = next(day for day in days if day["read_on"] == "2026-03-02")
    assert bad["compliant"] is False
    assert set(bad["problems"]) == {"ct_below_required", "dechlor_residual_high"}
    with pytest.raises(DomainError, match="cannot exceed"):
        chlorination.record_reading(store, ACTOR, "NORTH", "2026-03-03", 1.0, 2.0, 30.0, 1000.0)
    with pytest.raises(DomainError):
        chlorination.record_reading(store, ACTOR, "NORTH", "2026-03-01", 2.0, 1.0, 30.0, 1000.0)
    with pytest.raises(DomainError, match="ph"):
        chlorination.record_reading(
            store, ACTOR, "NORTH", "2026-03-04", 2.0, 1.0, 30.0, 1000.0, ph=15.0
        )
    with pytest.raises(DomainError, match="temperature"):
        chlorination.record_reading(
            store, ACTOR, "NORTH", "2026-03-04", 2.0, 1.0, 30.0, 1000.0, temperature_c=50.0
        )


def test_summary_trend_compare(store: Store, seeded: None) -> None:
    summary = chlorination.chlorination_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["days"] == 2
    assert summary["compliant_days"] == 1
    assert summary["compliance_pct"] == 50.0
    assert summary["worst_day"] == "2026-03-02"
    assert summary["ct_shortfall_days"] == ["2026-03-02"]
    assert summary["dechlor_breach_days"] == ["2026-03-02"]
    assert summary["chlorine_kg"] == pytest.approx(50.0 + 36.0)
    assert summary["partial"] is False
    trend = chlorination.chlorination_trend(store, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["months"][0]["compliance_pct"] == 50.0
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    chlorination.record_reading(store, ACTOR, "SOUTH", "2026-03-01", 2.0, 1.0, 60.0, 10000.0)
    compared = chlorination.compare_plants(store, "2026-03-01", "2026-03-31")
    assert compared["best_compliance"] == "SOUTH"
    empty = chlorination.chlorination_summary(store, "SOUTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["compliance_pct"] is None


def test_dose_for_target() -> None:
    result = chlorination.dose_for_target(1.0, 1.5, 45.0)
    assert result["dose_mg_l"] == 2.5
    assert result["achieved_ct"] == 45.0
    with pytest.raises(DomainError):
        chlorination.dose_for_target(-1.0, 1.0, 30.0)


def test_chlorination_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    payload = cli_ok(
        "chlorination",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--dose-mg-l",
        "2.5",
        "--residual-mg-l",
        "1.0",
        "--contact-minutes",
        "45",
        "--flow-m3d",
        "20000",
    )
    assert payload["compliant"] is True
    code, payload = cli(
        "chlorination",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--dose-mg-l",
        "1.0",
        "--residual-mg-l",
        "0.2",
        "--contact-minutes",
        "30",
        "--flow-m3d",
        "20000",
    )
    assert code == 1
    assert payload["compliant"] is False
    code, summary = cli("chlorination", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["compliance_pct"] == 50.0
    assert cli_ok("chlorination", "readings", "--plant", "NORTH")
    assert cli_ok("chlorination", "trend", "--plant", "NORTH")["months"]
    code, compared = cli(
        "chlorination", "compare", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert compared["best_compliance"] == "NORTH"
