"""Pure statistical model behind effluent percentile forecasting.

Method, stated plainly so a regulator can reproduce it: fit a
least-squares line to the natural log of each effluent result
against days, and treat the residuals as normal with the fitted
residual standard deviation. The projected median at the horizon
is ``exp(intercept + slope * x)``; the projected p-th percentile
is ``exp(mu + z_p * sd)`` with ``z_p`` the standard-normal
quantile, and a mean term is judged on the lognormal mean
``exp(mu + sd^2 / 2)``. The breach probability is the fitted
chance that one future result exceeds the limit,
``1 - Phi((ln limit - mu) / sd)``. Nothing here touches the
store: ``permit_percentile`` gathers results, freezes runs and
raises alerts around this model.
"""

from __future__ import annotations

import math
from datetime import date
from statistics import NormalDist
from typing import Any

from settlepoint.errors import invalid
from settlepoint.spc import least_squares, normal_cdf

Row = dict[str, Any]
MIN_RESULTS = 5
MIN_SPAN_DAYS = 14
RISK_BANDS = ("critical", "high", "watch", "low", "unknown")
_NORMAL = NormalDist()


def z_for_percentile(pct: float) -> float:
    """Standard-normal quantile for a percentile strictly inside 0-100."""
    if not 0.0 < pct < 100.0:
        raise invalid("percentile", "must be between 0 and 100, exclusive")
    return _NORMAL.inv_cdf(pct / 100.0)


def fit_log_trend(points: list[tuple[date, float]]) -> Row:
    """Least-squares fit of ln(value) on days since the first point.

    Non-positive results cannot enter a log fit; they are counted
    as excluded rather than silently dropped or nudged.
    """
    usable = sorted((day, value) for day, value in points if value > 0)
    excluded = len(points) - len(usable)
    if len(usable) < 3:
        return {
            "results_used": len(usable),
            "results_excluded": excluded,
            "span_days": 0,
            "slope_log_per_day": None,
            "intercept_log": None,
            "residual_log_sd": None,
            "first_on": usable[0][0].isoformat() if usable else None,
            "latest_on": usable[-1][0].isoformat() if usable else None,
            "partial": True,
        }
    first = usable[0][0]
    xs = [float((day - first).days) for day, _ in usable]
    ys = [math.log(value) for _, value in usable]
    count = len(xs)
    slope, intercept, _r_squared, sd = least_squares(xs, ys)
    return {
        "results_used": count,
        "results_excluded": excluded,
        "span_days": (usable[-1][0] - first).days,
        "slope_log_per_day": slope,
        "intercept_log": intercept,
        "residual_log_sd": sd,
        "first_on": first.isoformat(),
        "latest_on": usable[-1][0].isoformat(),
        "partial": count < MIN_RESULTS or (usable[-1][0] - first).days < MIN_SPAN_DAYS,
    }


def breach_probability(mu_log: float, sd_log: float, limit: float) -> float:
    """Percent chance one future result exceeds the limit, fitted model."""
    if limit <= 0:
        raise invalid("limit_value", "must be positive")
    if sd_log <= 1e-12:
        return 100.0 if math.exp(mu_log) >= limit else 0.0
    return round(100.0 * (1.0 - normal_cdf((math.log(limit) - mu_log) / sd_log)), 2)


def risk_band(ratio: float | None, alert_fraction: float, partial: bool) -> str:
    """Band from projected-value/limit ratio against the alert fraction."""
    if ratio is None or partial:
        return "unknown"
    if ratio >= 1.0:
        return "critical"
    if ratio >= alert_fraction:
        return "high"
    if ratio >= 0.7:
        return "watch"
    return "low"


def alert_level(ratio: float, alert_fraction: float) -> str | None:
    """Alert level for a projected ratio, or None below the threshold."""
    if ratio >= 1.0:
        return "critical"
    if ratio >= 0.95:
        return "warning"
    if ratio >= alert_fraction:
        return "watch"
    return None
