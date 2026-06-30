"""Permit edge paths: flags, alert guards, term windows, thin forecasts."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from settlepoint import (
    compliance,
    permit_accuracy,
    permit_alerts,
    permit_forecast,
    permit_percentile,
    permit_percentile_model,
    permit_terms,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, seed_active_permit_term, seed_weekly_effluent


def test_breach_probability_rejects_non_positive_limit() -> None:
    for limit in (0.0, -25.0):
        with pytest.raises(DomainError) as exc:
            permit_percentile_model.breach_probability(3.0, 0.5, limit)
        assert exc.value.code == "invalid_input"
        assert exc.value.message == "limit_value: must be positive"


def test_term_in_force_window_boundaries() -> None:
    term = {"status": "active", "effective_from": "2026-03-01", "effective_to": "2026-03-31"}
    assert permit_terms.term_in_force(term, date(2026, 2, 28)) is False
    assert permit_terms.term_in_force(term, date(2026, 3, 1)) is True
    assert permit_terms.term_in_force(term, date(2026, 3, 31)) is True
    assert permit_terms.term_in_force(term, date(2026, 4, 1)) is False
    open_ended = {**term, "effective_to": None}
    assert permit_terms.term_in_force(open_ended, date(2030, 1, 1)) is True
    assert permit_terms.term_in_force({**term, "status": "draft"}, date(2026, 3, 15)) is False


def test_forecast_term_flags_draft_future_term_on_suspended_permit(
    store: Store, plant: dict[str, object]
) -> None:
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    # Draft term whose window has not started, on a suspended permit:
    # all three flags fire, in order, and the answer is partial.
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", 25.0, "mg/L", "2027-01-01")
    compliance.set_permit_status(store, ACTOR, "P1", "suspended")
    seed_weekly_effluent(store, [20.0] * 8)
    outcome = permit_percentile.forecast_term(store, "T1", as_of="2026-02-19")
    assert outcome["flags"] == ["term_not_active", "term_not_in_force", "permit_not_active"]
    assert outcome["partial"] is True
    assert outcome["projected_value"] == pytest.approx(20.0)
    assert outcome["projected_ratio"] == pytest.approx(0.8)


def test_create_run_alert_code_below_threshold_raises_nothing(
    store: Store, plant: dict[str, object]
) -> None:
    seed_active_permit_term(store)
    # Constant 20 / 25 = 0.8, below the 0.85 alert fraction: an alert
    # code was supplied but no alert level is reached.
    seed_weekly_effluent(store, [20.0] * 8)
    run = permit_percentile.create_run(
        store, ACTOR, "R1", "T1", as_of="2026-02-19", alert_code="A1"
    )
    assert run["alert_needed"] is False
    assert run["alert_raised"] is None
    assert store.query_all("SELECT code FROM permit_forecast_alerts") == []


def test_create_run_duplicate_alert_code_rolls_back_run(
    store: Store, plant: dict[str, object]
) -> None:
    seed_active_permit_term(store)
    seed_weekly_effluent(store, [22.5] * 8)
    permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19", alert_code="A1")
    with pytest.raises(DomainError) as exc:
        permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19", alert_code="A1")
    assert exc.value.code == "duplicate"
    assert exc.value.message == "permit forecast alert 'A1' already exists"
    # The whole run rolled back with the refused alert.
    with pytest.raises(DomainError) as exc:
        permit_percentile.get_run(store, "R2")
    assert exc.value.code == "not_found"


def test_verify_duplicate_code_and_supersede_verified(
    store: Store, plant: dict[str, object]
) -> None:
    seed_active_permit_term(store)
    seed_weekly_effluent(store, [22.5] * 8)
    permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19", alert_code="A1")
    permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19", alert_code="A2")
    # Two open alerts: the summary keeps the first as oldest open.
    summary = permit_alerts.alert_summary(store)
    assert summary["open"] == 2
    assert summary["by_level"] == {"watch": 2, "warning": 0, "critical": 0}
    assert summary["oldest_open"] == {"code": "A1", "raised_on": "2026-02-19"}
    seed_weekly_effluent(store, [22.5, 22.5, 22.5], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["pct_error"] == pytest.approx(0.0)
    assert verified["verdict"] == "accurate"
    with pytest.raises(DomainError) as exc:
        permit_accuracy.verify_run(store, ACTOR, "V1", "R2", "2026-03-20")
    assert exc.value.code == "duplicate"
    assert exc.value.message == "permit run verification 'V1' already exists"
    with pytest.raises(DomainError) as exc:
        permit_percentile.supersede_run(store, ACTOR, "R1")
    assert exc.value.code == "invalid_input"
    assert exc.value.message == "status: a verified run is evidence and cannot be superseded"
    assert permit_percentile.get_run(store, "R1")["status"] == "verified"


def test_thin_series_is_unknown_and_poor_quality() -> None:
    start = date(2026, 1, 1)
    buckets = [(start, 10.0, 1), (start + timedelta(days=7), 11.0, 1)]
    outcome = permit_forecast.assess_series(buckets, 25.0, date(2026, 1, 8), 90)
    # Two buckets: projected 11 at as_of, but too thin for a band.
    assert outcome["projected_value"] == pytest.approx(11.0)
    assert outcome["headroom_pct"] == pytest.approx(56.0)
    assert outcome["risk_band"] == "unknown"
    assert outcome["data_quality"] == "poor"
    assert outcome["partial"] is True


def test_scenario_without_results_has_no_required_reduction(
    store: Store, plant: dict[str, object]
) -> None:
    compliance.create_permit(
        store, ACTOR, "PER1", "NORTH", "Environment Agency", "2026-01-01", "2030-12-31"
    )
    compliance.add_permit_limit(store, ACTOR, "PER1", "cod", 125.0, "mg/L", "daily")
    scenario = permit_forecast.forecast_scenario(
        store, "PER1", "cod", 20.0, as_of="2026-03-05", horizon_days=90
    )
    assert scenario["projected_horizon_value"] is None
    assert scenario["required_reduction_pct"] is None
    assert scenario["scenario"]["buckets"] == 0
    assert scenario["scenario"]["projected_value"] is None
    assert scenario["partial"] is True
