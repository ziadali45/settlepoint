"""Permit compliance forecasting from recent effluent lab results.

For one permit limit, recent effluent results are bucketed the way
the limit averages (instant, daily, weekly or monthly means), a
least-squares line is fitted through the buckets, and the line is
projected to a breach date with a variability band from the
residuals. Thin or stale data is graded as such and makes the
answer partial: a forecast from two points is a guess, and the
output says so rather than dressing it as a date.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from settlepoint import ranking, specs

Row = dict[str, Any]
RISK_ORDER = {"breached": 0, "high": 1, "medium": 2, "low": 3, "unknown": 4}
MIN_BUCKETS = 3
MIN_SPAN_DAYS = 7


def _bucket_start(day: date, averaging: str) -> date:
    if averaging == "monthly":
        return day.replace(day=1)
    if averaging == "weekly":
        return day - timedelta(days=day.weekday())
    return day


def bucket_results(rows: list[Row], averaging: str) -> list[tuple[date, float, int]]:
    """(bucket date, mean value, results) honouring the averaging period.

    Instant limits judge every result on its own, so each result is
    its own bucket; the other periods average within the period the
    way the permit limit itself does.
    """
    grouped: dict[str, list[float]] = {}
    starts: dict[str, date] = {}
    for row in rows:
        sampled = specs.parse_datetime(str(row["sampled_at"]), "sampled_at")
        if averaging == "instant":
            key = str(row["sampled_at"]) + str(row.get("sample_code", ""))
            start = sampled.date()
        else:
            start = _bucket_start(sampled.date(), averaging)
            key = start.isoformat()
        grouped.setdefault(key, []).append(float(row["value"]))
        starts[key] = start
    buckets = [
        (starts[key], sum(values) / len(values), len(values)) for key, values in grouped.items()
    ]
    return sorted(buckets)


def _regress(xs: list[float], ys: list[float]) -> tuple[float, float, float, float]:
    """Slope, intercept, R-squared and residual standard deviation."""
    count = len(xs)
    mean_x, mean_y = sum(xs) / count, sum(ys) / count
    sxx = sum((x - mean_x) ** 2 for x in xs)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / sxx
        if sxx > 0
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True)]
    ss_res = sum(r * r for r in residuals)
    ss_tot = sum((y - mean_y) ** 2 for y in ys)
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else (1.0 if ss_res == 0 else 0.0)
    sd = math.sqrt(ss_res / (count - 2)) if count > 2 else 0.0
    return slope, intercept, r_squared, sd


def _breach_probability(projected: float, limit: float, sd: float) -> float:
    """Normal-model chance the horizon value reaches the limit, percent."""
    if sd <= 1e-12:
        return 100.0 if projected >= limit else 0.0
    z_score = (limit - projected) / sd
    return round(50.0 * (1.0 - math.erf(z_score / math.sqrt(2.0))), 1)


def assess_series(
    buckets: list[tuple[date, float, int]],
    limit: float,
    as_of: date,
    horizon_days: int,
    *,
    scale: float = 1.0,
) -> Row:
    """Trend, headroom, breach timing and risk band for one series.

    ``scale`` applies a load-reduction scenario to every bucket
    before fitting, so slope, projection and probability all move
    together instead of only the headline number.
    """
    if not buckets:
        return {
            "buckets": 0,
            "results_used": 0,
            "span_days": 0,
            "risk_band": "unknown",
            "data_quality": "poor",
            "partial": True,
        }
    first_day = buckets[0][0]
    xs = [float((day - first_day).days) for day, _, _ in buckets]
    ys = [value * scale for _, value, _ in buckets]
    slope, intercept, r_squared, sd = _regress(xs, ys)
    x_as_of = float((as_of - first_day).days)
    projected_now = intercept + slope * x_as_of
    projected_horizon = intercept + slope * (x_as_of + horizon_days)
    latest_day, latest_value = buckets[-1][0], ys[-1]
    span = (buckets[-1][0] - first_day).days
    thin = len(buckets) < MIN_BUCKETS or span < MIN_SPAN_DAYS
    headroom = ranking.pct(limit - projected_now, limit) if limit > 0 else None
    breach_date: str | None = None
    days_to_breach: float | None = None
    if slope > 0:
        breach_x = (limit - intercept) / slope
        days_to_breach = round(breach_x - x_as_of, 1)
        breach_date = (first_day + timedelta(days=math.ceil(breach_x))).isoformat()
    if latest_value > limit or projected_now >= limit:
        band = "breached"
    elif thin:
        band = "unknown"
    elif (days_to_breach is not None and days_to_breach <= 30) or (
        headroom is not None and headroom < 5
    ):
        band = "high"
    elif (days_to_breach is not None and days_to_breach <= 90) or (
        headroom is not None and headroom < 25
    ):
        band = "medium"
    else:
        band = "low"
    recency = (as_of - latest_day).days
    if len(buckets) >= 8 and span >= 28 and recency <= 14:
        quality = "good"
    elif len(buckets) >= 4 and recency <= 45:
        quality = "fair"
    else:
        quality = "poor"
    mean_y = sum(ys) / len(ys)
    return {
        "buckets": len(buckets),
        "results_used": sum(count for _, _, count in buckets),
        "span_days": span,
        "first_bucket_on": first_day.isoformat(),
        "latest_bucket_on": latest_day.isoformat(),
        "days_since_latest": recency,
        "latest_value": round(latest_value, 4),
        "mean_value": round(mean_y, 4),
        "max_value": round(max(ys), 4),
        "slope_per_day": round(slope, 6),
        "slope_per_30_days": round(slope * 30.0, 4),
        "r_squared": round(r_squared, 4),
        "residual_sd": round(sd, 4),
        "variability_cv_pct": ranking.pct(sd, mean_y) if mean_y > 0 else None,
        "projected_value": round(projected_now, 4),
        "projected_horizon_value": round(projected_horizon, 4),
        "headroom_pct": headroom,
        "breach_date": breach_date,
        "days_to_breach": days_to_breach,
        "breach_probability_pct": _breach_probability(projected_horizon, limit, sd),
        "risk_band": band,
        "data_quality": quality,
        "partial": thin or quality == "poor",
    }
