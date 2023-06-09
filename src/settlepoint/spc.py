"""Statistical process control over effluent quality results.

Permit compliance asks "did we breach?"; process control asks the
earlier question "is the process drifting?". Control charts here use
the classic Shewhart rules on sampled results for one plant, sample
point and parameter: points beyond three sigma, two of three beyond
two sigma on one side, runs of eight on one side of the mean, and
trends of six. Baselines freeze a reference period's mean and spread
so later performance is judged against a stable process, not against
itself.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store

MIN_BASELINE_SAMPLES = 8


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


def _series(
    store: Store, plant_code: str, point: str, parameter: str, since: str | None, until: str | None
) -> tuple[dict[str, Any], str, str, list[dict[str, Any]]]:
    plant = get_plant(store, plant_code)
    point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    rows = store.query_all(
        "SELECT s.code AS sample_code, s.sampled_at, r.value, r.unit"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE s.plant_code = ? AND s.point = ? AND r.parameter = ?"
        " AND (? IS NULL OR date(s.sampled_at) >= ?)"
        " AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY s.sampled_at, s.code",
        (plant["code"], point, parameter, *specs.optional_date_range(since, until)),
    )
    return plant, point, parameter, rows


def _rule_violations(values: list[float], centre: float, spread: float) -> list[dict[str, Any]]:
    """Shewhart rule hits as {index, rule} entries, in series order."""
    hits: list[dict[str, Any]] = []
    if spread <= 0:
        return hits
    z_scores = [(value - centre) / spread for value in values]
    for index, z_score in enumerate(z_scores):
        if abs(z_score) > 3.0:
            hits.append({"index": index, "rule": "beyond_3sigma", "z": round(z_score, 3)})
    for index in range(2, len(z_scores)):
        window = z_scores[index - 2 : index + 1]
        if sum(1 for z in window if z > 2.0) >= 2 or sum(1 for z in window if z < -2.0) >= 2:
            hits.append({"index": index, "rule": "two_of_three_beyond_2sigma"})
    run_side = 0
    run_length = 0
    for index, value in enumerate(values):
        side = 1 if value > centre else -1 if value < centre else 0
        if side != 0 and side == run_side:
            run_length += 1
        else:
            run_side, run_length = side, 1 if side else 0
        if run_length == 8:
            hits.append({"index": index, "rule": "run_of_8_same_side"})
    for index in range(5, len(values)):
        window = values[index - 5 : index + 1]
        rising = all(window[i] < window[i + 1] for i in range(5))
        falling = all(window[i] > window[i + 1] for i in range(5))
        if rising or falling:
            hits.append({"index": index, "rule": "trend_of_6"})
    return sorted(hits, key=lambda hit: (hit["index"], hit["rule"]))


def control_chart(
    store: Store,
    plant_code: str,
    point: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
    *,
    centre: float | None = None,
    spread: float | None = None,
) -> dict[str, Any]:
    """Chart one result series; centre/spread default to the series itself.

    Passing a frozen baseline centre/spread judges the series against
    the reference process instead of its own average.
    """
    plant, point, parameter, rows = _series(store, plant_code, point, parameter, since, until)
    values = [float(row["value"]) for row in rows]
    if not values:
        return {
            "plant_code": plant["code"],
            "point": point,
            "parameter": parameter,
            "samples": 0,
            "points": [],
            "violations": [],
            "in_control": False,
            "partial": True,
        }
    chart_centre = centre if centre is not None else mean(values)
    chart_spread = spread if spread is not None else sample_stddev(values)
    violations = _rule_violations(values, chart_centre, chart_spread)
    by_index: dict[int, list[str]] = {}
    for hit in violations:
        by_index.setdefault(int(hit["index"]), []).append(str(hit["rule"]))
    points = []
    for index, row in enumerate(rows):
        value = float(row["value"])
        points.append(
            {
                "sample_code": row["sample_code"],
                "sampled_at": row["sampled_at"],
                "value": value,
                "unit": row["unit"],
                "z": round((value - chart_centre) / chart_spread, 3) if chart_spread else None,
                "rules": by_index.get(index, []),
            }
        )
    return {
        "plant_code": plant["code"],
        "point": point,
        "parameter": parameter,
        "samples": len(values),
        "mean": round(mean(values), 6),
        "stddev": round(sample_stddev(values), 6),
        "centre_line": round(chart_centre, 6),
        "upper_control_limit": round(chart_centre + 3 * chart_spread, 6),
        "lower_control_limit": round(chart_centre - 3 * chart_spread, 6),
        "upper_warning_limit": round(chart_centre + 2 * chart_spread, 6),
        "lower_warning_limit": round(chart_centre - 2 * chart_spread, 6),
        "min": min(values),
        "max": max(values),
        "median": round(percentile(values, 50), 6),
        "p95": round(percentile(values, 95), 6),
        "points": points,
        "violations": violations,
        "violation_count": len(violations),
        "in_control": not violations,
        "partial": len(values) < MIN_BASELINE_SAMPLES,
    }
