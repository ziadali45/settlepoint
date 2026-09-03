"""Trade-effluent risk: weighted score, bands, watchlist, reports."""

from __future__ import annotations

import pytest

from settlepoint import (
    billing,
    trade,
    trade_discharges,
    trade_risk,
    trade_risk_inspections,
    trade_risk_reports,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _assess_with_factors(store: Store, code: str, assessed_on: str) -> dict[str, object]:
    return trade_risk.assess(
        store,
        ACTOR,
        code,
        "CONS1",
        assessed_on,
        toxic_substance_count=1,
        inhibitory_substance_count=1,
        spill_count_12m=1,
        spill_volume_m3=2.0,
    )


def _seed(store: Store) -> None:
    billing.create_customer(store, ACTOR, "ACME", "Acme Chemicals")
    trade.create_consent(store, ACTOR, "CONS1", "ACME", "NORTH", "2026-01-01", "2027-01-01", 250.0)
    trade.add_consent_limit(store, ACTOR, "CONS1", "bod5", 100.0, "mg/L")
    trade_discharges.record_discharge(store, ACTOR, "CONS1", "2026-02-01", 100.0)
    trade_discharges.record_discharge(store, ACTOR, "CONS1", "2026-02-02", 300.0)
    trade_discharges.add_discharge_result(
        store, ACTOR, "CONS1", "2026-02-02", "bod5", 150.0, "mg/L"
    )


def test_component_scores_and_bands() -> None:
    scores = trade_risk.component_scores(0.5, 1, 1, 2, 1, 2.0)
    assert scores == {
        "variability_score": 12.5,
        "substance_score": 15.0,
        "compliance_score": 12.0,
        "spill_score": 7.0,
    }
    capped = trade_risk.component_scores(3.0, 9, 9, 9, 9, 99.0)
    assert sum(capped.values()) == 100.0
    assert trade_risk.band_for(24.99) == ("low", 365)
    assert trade_risk.band_for(25.0) == ("moderate", 180)
    assert trade_risk.band_for(50.0) == ("high", 90)
    assert trade_risk.band_for(75.0) == ("critical", 30)


def test_assess_derives_variability_and_breaches(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    # Flows 100/300: mean 200, population stdev 100, cv 0.5.
    # One flow breach (300 > 250) and one result breach (150 > 100).
    result = _assess_with_factors(store, "A1", "2026-03-01")
    assert result["discharge_days"] == 2
    assert result["load_variability_cv"] == 0.5
    assert result["mean_utilisation_pct"] == 80.0
    assert result["compliance_breaches"] == 2
    assert result["assessed_results"] == 1
    assert result["variability_score"] == 12.5
    assert result["substance_score"] == 15.0
    assert result["compliance_score"] == 12.0
    assert result["spill_score"] == 7.0
    assert result["total_score"] == 46.5
    assert result["band"] == "moderate"
    assert result["inspection_interval_days"] == 180
    assert result["next_inspection_on"] == "2026-08-28"
    assert result["partial"] is False
    assert result["weights"] == trade_risk.WEIGHTS


def test_history_watchlist_and_due(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    trade_risk.assess(store, ACTOR, "A1", "CONS1", "2026-03-01")
    worse = trade_risk.assess(
        store,
        ACTOR,
        "A2",
        "CONS1",
        "2026-04-01",
        toxic_substance_count=2,
        inhibitory_substance_count=1,
        spill_count_12m=2,
        spill_volume_m3=5.0,
    )
    # 12.5 + 20 + 12 + 15 = 59.5, high, quarterly.
    assert worse["total_score"] == 59.5
    assert worse["band"] == "high"
    assert worse["next_inspection_on"] == "2026-06-30"
    history = trade_risk.consent_history(store, "CONS1")
    assert history["latest_score"] == 59.5
    assert history["score_change"] == 35.0
    watch = trade_risk.watchlist(store)
    assert [row["code"] for row in watch["entries"]] == ["A2"]
    assert watch["high"] == 1
    due = trade_risk_inspections.due_inspections(store, as_of="2026-07-15")
    assert [row["code"] for row in due["due"]] == ["A2"]
    assert due["due"][0]["days_overdue"] == 15
    trade_risk_inspections.record_inspection(store, ACTOR, "I1", "A2", "2026-07-16", "advisory")
    assert trade_risk_inspections.due_inspections(store, as_of="2026-07-20")["due"] == []
    inspections = trade_risk_inspections.list_inspections(store, consent_code="CONS1")
    assert inspections[0]["outcome"] == "advisory"


def test_assess_refusals(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    with pytest.raises(DomainError):
        trade_risk.assess(store, ACTOR, "A1", "CONS1", "2026-03-01", spill_volume_m3=1.0)
    with pytest.raises(DomainError):
        trade_risk.assess(store, None, "A1", "CONS1", "2026-03-01")
    with pytest.raises(DomainError):
        trade_risk.watchlist(store, min_score=101.0)
    trade_risk.assess(store, ACTOR, "A1", "CONS1", "2026-03-01")
    with pytest.raises(DomainError):
        trade_risk_inspections.record_inspection(store, ACTOR, "I1", "A1", "2026-02-01", "advisory")
    with pytest.raises(DomainError):
        trade_risk_inspections.record_inspection(
            store, ACTOR, "I2", "A1", "2026-03-02", "enforcement"
        )


def test_risk_reports(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    _assess_with_factors(store, "A1", "2026-03-01")
    summary = trade_risk_reports.risk_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["assessments"] == 1
    assert summary["mean_score"] == 46.5
    assert summary["by_band"] == {"low": 0, "moderate": 1, "high": 0, "critical": 0}
    assert summary["compliance_breaches"] == 2
    assert summary["worst"][0]["consent_code"] == "CONS1"
    trend = trade_risk_reports.risk_trend(store, "NORTH")
    assert trend["months"][0]["mean_score"] == 46.5
    compared = trade_risk_reports.compare_risk(store, "2026-03-01", "2026-03-31")
    assert compared["plants"][0]["mean_score"] == 46.5
    empty = trade_risk_reports.risk_summary(store, "NORTH", "2026-05-01", "2026-05-31")
    assert empty["partial"] is True
    assert empty["mean_score"] is None
