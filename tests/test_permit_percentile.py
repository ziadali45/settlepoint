"""Percentile forecasting maths, checked against hand calculations."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from settlepoint import compliance, permit_accuracy, permit_percentile, permit_terms
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"
DAY = date(2026, 1, 1)


def _term_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "limit_kind": "percentile",
        "percentile": 95.0,
        "limit_value": 25.0,
        "alert_fraction": 0.85,
    }
    row.update(overrides)
    return row


def test_z_for_percentile_known_quantiles() -> None:
    assert permit_percentile.z_for_percentile(50.0) == pytest.approx(0.0, abs=1e-12)
    assert permit_percentile.z_for_percentile(95.0) == pytest.approx(1.644854, abs=1e-6)
    assert permit_percentile.z_for_percentile(99.0) == pytest.approx(2.326348, abs=1e-6)
    assert permit_percentile.z_for_percentile(90.0) == pytest.approx(1.281552, abs=1e-6)
    with pytest.raises(DomainError):
        permit_percentile.z_for_percentile(100.0)


def test_exact_exponential_series_recovers_slope() -> None:
    # 10 * exp(0.01 * days): log slope exactly 0.01/day, no residual.
    points = [
        (DAY + timedelta(days=days), 10.0 * math.exp(0.01 * days)) for days in (0, 10, 20, 30, 40)
    ]
    fit = permit_percentile.fit_log_trend(points)
    assert fit["results_used"] == 5
    assert fit["span_days"] == 40
    assert fit["slope_log_per_day"] == pytest.approx(0.01, abs=1e-12)
    assert fit["intercept_log"] == pytest.approx(math.log(10.0), abs=1e-12)
    assert fit["residual_log_sd"] == pytest.approx(0.0, abs=1e-12)
    assert fit["partial"] is False
    # Horizon 10 days past day 40: median 10*exp(0.5) = 16.4872, and
    # with zero spread the p95 equals the median.
    projected = permit_percentile.project(fit, _term_row(), DAY + timedelta(days=40), 10)
    assert projected["projected_median"] == pytest.approx(16.487213, abs=1e-6)
    assert projected["projected_percentile"] == pytest.approx(16.487213, abs=1e-6)
    assert projected["projected_ratio"] == pytest.approx(16.487213 / 25.0, abs=1e-6)
    assert projected["headroom_pct"] == pytest.approx(34.05, abs=0.01)
    assert projected["breach_probability_pct"] == 0.0
    assert projected["risk_band"] == "low"
    assert projected["alert_threshold_value"] == pytest.approx(21.25)


def test_spread_series_projected_percentile() -> None:
    # ln values 0, 1, 0 on consecutive days: slope 0, intercept 1/3,
    # residuals -1/3, 2/3, -1/3, sd = sqrt(2/3) = 0.816497.
    points = [(DAY, 1.0), (DAY + timedelta(days=1), math.e), (DAY + timedelta(days=2), 1.0)]
    fit = permit_percentile.fit_log_trend(points)
    assert fit["slope_log_per_day"] == pytest.approx(0.0, abs=1e-12)
    assert fit["residual_log_sd"] == pytest.approx(0.816497, abs=1e-6)
    projected = permit_percentile.project(
        fit, _term_row(limit_value=10.0), DAY + timedelta(days=2), 30
    )
    # Median exp(1/3) = 1.395612; p95 exp(1/3 + 1.644854*0.816497).
    assert projected["projected_median"] == pytest.approx(1.395612, abs=1e-6)
    assert projected["projected_percentile"] == pytest.approx(5.346011, abs=1e-6)
    assert projected["headroom_pct"] == pytest.approx(46.54, abs=0.01)
    # Thin data (3 results, 2-day span) must not dress up as a band.
    assert projected["partial"] is True
    assert projected["risk_band"] == "unknown"


def test_mean_term_projects_lognormal_mean() -> None:
    points = [(DAY, 1.0), (DAY + timedelta(days=1), math.e), (DAY + timedelta(days=2), 1.0)]
    fit = permit_percentile.fit_log_trend(points)
    term = _term_row(limit_kind="mean", percentile=None, limit_value=10.0)
    projected = permit_percentile.project(fit, term, DAY + timedelta(days=2), 30)
    # exp(mu + sd^2/2) = exp(1/3 + 1/3) = exp(2/3) = 1.947734.
    assert projected["projected_value"] == pytest.approx(1.947734, abs=1e-6)
    assert projected["assessment_percentile"] == 50.0


def test_breach_probability_hand_value() -> None:
    # mu = ln 10, sd 0.5, limit 20: z = ln2/0.5 = 1.3863,
    # 1 - Phi(1.3863) = 0.0828 -> 8.28%.
    probability = permit_percentile.breach_probability(math.log(10.0), 0.5, 20.0)
    assert probability == pytest.approx(8.28, abs=0.01)
    # Median exactly at the limit with any spread: 50%.
    assert permit_percentile.breach_probability(math.log(20.0), 0.5, 20.0) == 50.0
    # Zero spread is a step function.
    assert permit_percentile.breach_probability(math.log(30.0), 0.0, 20.0) == 100.0
    assert permit_percentile.breach_probability(math.log(10.0), 0.0, 20.0) == 0.0


def test_risk_band_thresholds() -> None:
    band = permit_percentile.risk_band
    assert band(1.0, 0.85, False) == "critical"
    assert band(1.4, 0.85, False) == "critical"
    assert band(0.85, 0.85, False) == "high"
    assert band(0.849, 0.85, False) == "watch"
    assert band(0.7, 0.85, False) == "watch"
    assert band(0.699, 0.85, False) == "low"
    assert band(1.4, 0.85, True) == "unknown"
    assert band(None, 0.85, False) == "unknown"


def test_alert_levels() -> None:
    level = permit_percentile.alert_level
    assert level(1.0, 0.85) == "critical"
    assert level(0.95, 0.85) == "warning"
    assert level(0.949, 0.85) == "watch"
    assert level(0.85, 0.85) == "watch"
    assert level(0.849, 0.85) is None


def test_fit_excludes_non_positive_and_thin_data() -> None:
    points = [(DAY, 0.0), (DAY + timedelta(days=7), 10.0)]
    fit = permit_percentile.fit_log_trend(points)
    assert fit["results_used"] == 1
    assert fit["results_excluded"] == 1
    assert fit["slope_log_per_day"] is None
    projected = permit_percentile.project(fit, _term_row(), DAY, 90)
    assert projected["projected_value"] is None
    assert projected["risk_band"] == "unknown"
    assert "fewer than three" in projected["basis"]


def _seed_effluent(store: Store, values: list[float], start: date = DAY) -> None:
    for index, value in enumerate(values):
        day = start + timedelta(days=7 * index)
        code = f"OUT{index}"
        compliance.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T09:00:00Z", "sam"
        )
        compliance.add_result(store, ACTOR, code, "bod5", value, "mg/L")


def _active_term(store: Store, limit: float = 25.0) -> None:
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", limit, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")


def test_rolling_percentile_windows() -> None:
    # Values 1..20 daily; trailing 10 days at day 20 are 11..20,
    # p95 rank 0.95*9 = 8.55 -> 19 + 0.55 = 19.55. Prior 1..10 -> 9.55.
    points = [(DAY + timedelta(days=index), float(index + 1)) for index in range(20)]
    rolling = permit_percentile.rolling_percentile(points, 95.0, DAY + timedelta(days=19), 10)
    assert rolling["results"] == 10
    assert rolling["rolling_percentile"] == pytest.approx(19.55)
    assert rolling["prior_percentile"] == pytest.approx(9.55)
    assert rolling["change_pct"] == pytest.approx(104.71, abs=0.01)
    empty = permit_percentile.rolling_percentile(points, 95.0, DAY - timedelta(days=30), 10)
    assert empty["rolling_percentile"] is None
    assert empty["partial"] is True


def test_forecast_term_constant_series(store: Store, plant: dict[str, object]) -> None:
    _active_term(store)
    _seed_effluent(store, [20.0] * 8)
    outcome = permit_percentile.forecast_term(
        store, "T1", horizon_days=90, lookback_days=365, as_of="2026-02-19"
    )
    # Constant 20 against a 25 limit: ratio 0.8, headroom 20%.
    assert outcome["projected_value"] == pytest.approx(20.0)
    assert outcome["projected_ratio"] == pytest.approx(0.8)
    assert outcome["headroom_pct"] == pytest.approx(20.0)
    assert outcome["risk_band"] == "watch"
    assert outcome["alert_needed"] is False
    assert outcome["rolling"]["rolling_percentile"] == pytest.approx(20.0)
    assert outcome["partial"] is False
    assert outcome["flags"] == []


def test_create_run_raises_watch_alert(store: Store, plant: dict[str, object]) -> None:
    _active_term(store)
    # Constant 22.5 / 25 = 0.9 ratio: above the 0.85 alert fraction,
    # below the 0.95 warning level, so a watch alert.
    _seed_effluent(store, [22.5] * 8)
    run = permit_percentile.create_run(
        store, ACTOR, "R1", "T1", as_of="2026-02-19", alert_code="A1"
    )
    assert run["status"] == "issued"
    assert run["projected_ratio"] == pytest.approx(0.9)
    assert run["headroom_pct"] == pytest.approx(10.0)
    assert run["risk_band"] == "high"
    assert run["alert_needed"] is True
    assert run["alert_raised"] == "A1"
    alert = store.fetch_code("permit_forecast_alerts", "alert", "A1")
    assert alert["level"] == "watch"
    assert alert["status"] == "open"
    assert alert["threshold_fraction"] == pytest.approx(0.85)


def test_create_run_without_alert_code_flags_only(store: Store, plant: dict[str, object]) -> None:
    _active_term(store, limit=20.0)
    _seed_effluent(store, [22.5] * 8)
    run = permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19")
    # 22.5 / 20 = 1.125: projected breach, critical, but no alert row
    # was authorised by a code.
    assert run["projected_ratio"] == pytest.approx(1.125)
    assert run["headroom_pct"] == pytest.approx(-12.5)
    assert run["risk_band"] == "critical"
    assert run["alert_needed"] is True
    assert run["alert_raised"] is None
    assert store.query_all("SELECT code FROM permit_forecast_alerts") == []


def test_run_supersede_and_list(store: Store, plant: dict[str, object]) -> None:
    _active_term(store)
    _seed_effluent(store, [20.0] * 8)
    permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19")
    permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19")
    superseded = permit_percentile.supersede_run(store, ACTOR, "R1")
    assert superseded["status"] == "superseded"
    issued = permit_percentile.list_runs(store, status="issued")
    assert [row["code"] for row in issued] == ["R2"]
    assert issued[0]["parameter"] == "bod5"
    with pytest.raises(DomainError, match="already exists"):
        permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19")


def test_horizon_table_crossings(store: Store, plant: dict[str, object]) -> None:
    _active_term(store)
    # Constant 22.5: ratio 0.9 at every horizon, so the alert
    # threshold is crossed immediately and the limit never is.
    _seed_effluent(store, [22.5] * 8)
    table = permit_accuracy.horizon_table(store, "T1", as_of="2026-02-19")
    assert [row["horizon_days"] for row in table["rows"]] == [30, 60, 90, 180, 365]
    assert all(row["projected_ratio"] == pytest.approx(0.9) for row in table["rows"])
    assert table["alert_crossing_horizon_days"] == 30
    assert table["limit_crossing_horizon_days"] is None
    assert table["partial"] is False
    with pytest.raises(DomainError, match="horizons"):
        permit_accuracy.horizon_table(store, "T1", horizons=(0,), as_of="2026-02-19")
