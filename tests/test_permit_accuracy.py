"""Forecast verification, accuracy aggregation and headroom reports."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from settlepoint import compliance, permit_accuracy, permit_percentile, permit_terms
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"
DAY = date(2026, 1, 1)


def _seed(store: Store, values: list[float], start: date, prefix: str) -> None:
    for index, value in enumerate(values):
        day = start + timedelta(days=7 * index)
        code = f"{prefix}{index}"
        compliance.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T09:00:00Z", "sam"
        )
        compliance.add_result(store, ACTOR, code, "bod5", value, "mg/L")


def _setup_run(store: Store, limit: float = 25.0, level: float = 20.0) -> None:
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", limit, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    _seed(store, [level] * 8, DAY, "OUT")
    # Eight weekly results end 2026-02-19; projection is the level.
    permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19")


def test_verdict_thresholds() -> None:
    assert permit_accuracy.verdict_for(20.0) == "accurate"
    assert permit_accuracy.verdict_for(-20.0) == "accurate"
    assert permit_accuracy.verdict_for(20.01) == "under_forecast"
    assert permit_accuracy.verdict_for(-45.0) == "over_forecast"
    assert permit_accuracy.verdict_for(None) == "insufficient_data"


def test_verify_accurate_run(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    # Actuals after as_of: 18, 20, 22 -> empirical p95 = 21.8,
    # error +1.8 on a 20.0 projection = +9.0%, inside 20%.
    _seed(store, [18.0, 20.0, 22.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["actual_percentile"] == pytest.approx(21.8)
    assert verified["actual_median"] == pytest.approx(20.0)
    assert verified["actual_max"] == pytest.approx(22.0)
    assert verified["error_value"] == pytest.approx(1.8)
    assert verified["pct_error"] == pytest.approx(9.0)
    assert verified["within_20pct"] == 1
    assert verified["verdict"] == "accurate"
    assert verified["window_start"] == "2026-02-20"
    assert permit_percentile.get_run(store, "R1")["status"] == "verified"
    with pytest.raises(DomainError, match="already verified"):
        permit_accuracy.verify_run(store, ACTOR, "V2", "R1", "2026-03-20")


def test_verify_under_forecast(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    # Actuals 30, 30, 30: p95 30, error +10 on 20 = +50%.
    _seed(store, [30.0, 30.0, 30.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["pct_error"] == pytest.approx(50.0)
    assert verified["within_20pct"] == 0
    assert verified["verdict"] == "under_forecast"


def test_verify_insufficient_actuals(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    _seed(store, [30.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["results_used"] == 1
    assert verified["actual_percentile"] == pytest.approx(30.0)
    assert verified["pct_error"] is None
    assert verified["verdict"] == "insufficient_data"


def test_verify_rejects_early_and_superseded(
    store: Store, plant: dict[str, object]
) -> None:
    _setup_run(store)
    with pytest.raises(DomainError, match="verified_on"):
        permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-02-19")
    permit_percentile.supersede_run(store, ACTOR, "R1")
    with pytest.raises(DomainError, match="superseded"):
        permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
