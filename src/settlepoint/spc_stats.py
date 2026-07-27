"""Pure statistics helpers behind process control and forecasts.

No store access: each function takes plain value lists, so control
charts, capability checks and the permit forecasts all share one
mean, spread, percentile, normal CDF and least-squares fit.
"""

from __future__ import annotations

import math

from settlepoint.errors import invalid


def mean(values: list[float]) -> float:
    if not values:
        raise invalid("values", "at least one value is required")
    return sum(values) / len(values)


def sample_stddev(values: list[float]) -> float:
    """Sample standard deviation (n-1); a single value has no spread."""
    if len(values) < 2:
        return 0.0
    centre = mean(values)
    return math.sqrt(sum((value - centre) ** 2 for value in values) / (len(values) - 1))


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolation percentile, matching common spreadsheet output."""
    if not values:
        raise invalid("values", "at least one value is required")
    if pct < 0 or pct > 100:
        raise invalid("pct", "must be between 0 and 100")
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return ordered[int(rank)]
    fraction = rank - lower
    return ordered[lower] + fraction * (ordered[upper] - ordered[lower])


def normal_cdf(z_score: float) -> float:
    """Standard normal cumulative probability via the error function."""
    return 0.5 * (1.0 + math.erf(z_score / math.sqrt(2.0)))


def least_squares(xs: list[float], ys: list[float]) -> tuple[float, float, float, float]:
    """Slope, intercept, R-squared and residual standard deviation.

    The one least-squares fit behind the permit forecasts: the
    bucketed linear forecast fits bucket means with it and the
    percentile forecast fits log results, so both report the same
    slope, intercept and residual spread for the same points. A
    vertical spread of x (``sxx`` zero) fits a flat line through
    the mean rather than dividing by zero.
    """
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
