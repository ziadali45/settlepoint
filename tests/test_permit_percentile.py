"""Percentile forecasting maths, checked against hand calculations."""

from __future__ import annotations

import math
from datetime import date, timedelta

import pytest

from settlepoint import compliance, permit_percentile, permit_terms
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
        (DAY + timedelta(days=days), 10.0 * math.exp(0.01 * days))
        for days in (0, 10, 20, 30, 40)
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
