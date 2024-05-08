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

from settlepoint import specs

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
