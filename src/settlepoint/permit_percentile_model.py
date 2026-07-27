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
from datetime import date, timedelta
from statistics import NormalDist
from typing import Any

from settlepoint import permit_terms, specs
from settlepoint.errors import invalid
from settlepoint.spc_stats import least_squares, normal_cdf

Row = dict[str, Any]
METHOD = "log_trend_residual"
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


def project(fit: Row, term: Row, as_of: date, horizon_days: int) -> Row:
    """Project the fitted distribution to as_of + horizon for one term."""
    limit = float(term["limit_value"])
    pct = permit_terms.assessment_percentile(term)
    base: Row = {
        "method": METHOD,
        "assessment_percentile": pct,
        "limit_value": limit,
        "alert_fraction": float(term["alert_fraction"]),
        "alert_threshold_value": round(limit * float(term["alert_fraction"]), 6),
        "results_used": fit["results_used"],
        "results_excluded": fit["results_excluded"],
        "span_days": fit["span_days"],
        "slope_log_per_day": (
            round(float(fit["slope_log_per_day"]), 8)
            if fit["slope_log_per_day"] is not None
            else None
        ),
        "residual_log_sd": (
            round(float(fit["residual_log_sd"]), 6) if fit["residual_log_sd"] is not None else None
        ),
    }
    if fit["slope_log_per_day"] is None:
        return {
            **base,
            "projected_value": None,
            "projected_median": None,
            "projected_percentile": None,
            "headroom_pct": None,
            "projected_ratio": None,
            "breach_probability_pct": None,
            "risk_band": "unknown",
            "basis": "fewer than three positive effluent results in the lookback window",
            "partial": True,
        }
    first = specs.parse_date(str(fit["first_on"]), "first_on")
    x_horizon = float((as_of + timedelta(days=horizon_days) - first).days)
    mu = float(fit["intercept_log"]) + float(fit["slope_log_per_day"]) * x_horizon
    sd = float(fit["residual_log_sd"])
    median = math.exp(mu)
    projected_pct = math.exp(mu + z_for_percentile(pct) * sd)
    projected = math.exp(mu + sd * sd / 2.0) if term["limit_kind"] == "mean" else projected_pct
    ratio = projected / limit
    partial = bool(fit["partial"])
    return {
        **base,
        "projected_value": round(projected, 6),
        "projected_median": round(median, 6),
        "projected_percentile": round(projected_pct, 6),
        "headroom_pct": round(100.0 * (limit - projected) / limit, 2),
        "projected_ratio": round(ratio, 6),
        "breach_probability_pct": breach_probability(mu, sd, limit),
        "risk_band": risk_band(ratio, float(term["alert_fraction"]), partial),
        "basis": (
            f"log trend on {fit['results_used']} results over {fit['span_days']}d; "
            f"p{pct:g} = exp(mu + z*sd), sd={sd:.4f} log units"
        ),
        "partial": partial,
    }
