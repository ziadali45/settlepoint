"""Effluent percentile forecasting: log trend plus residual spread.

Method, stated plainly so a regulator can reproduce it: take the
effluent results for the term's determinand inside the lookback
window, fit a least-squares line to the natural log of each result
against days, and treat the residuals as normal with the fitted
residual standard deviation. The projected median at the horizon
is ``exp(intercept + slope * x)``; the projected p-th percentile is
``exp(mu + z_p * sd)`` with ``z_p`` the standard-normal quantile,
and a mean term is judged on the lognormal mean
``exp(mu + sd^2 / 2)``. The breach probability is the fitted
chance that one future result exceeds the limit,
``1 - Phi((ln limit - mu) / sd)``. This builds on the bucketed
linear forecast in ``permit_forecast`` rather than repeating it:
that module projects bucket means, this one projects the
distribution a percentile consent actually binds.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import NormalDist
from typing import Any

from settlepoint import permit_terms, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.spc import normal_cdf, percentile
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
METHOD = "log_trend_residual"
MIN_RESULTS = 5
MIN_SPAN_DAYS = 14
RISK_BANDS = ("critical", "high", "watch", "low", "unknown")
RUN_STATUSES = ("issued", "verified", "superseded")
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
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    sxx = sum((x - mean_x) ** 2 for x in xs)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / sxx
        if sxx > 0
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True)]
    sd = math.sqrt(sum(r * r for r in residuals) / (count - 2))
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
