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
from settlepoint.errors import invalid, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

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


def set_baseline(
    store: Store,
    actor: str | None,
    plant_code: str,
    point: str,
    parameter: str,
    window_start: str,
    window_end: str,
) -> dict[str, Any]:
    """Freeze a reference window's mean/spread as the control baseline.

    At least ``MIN_BASELINE_SAMPLES`` results are required: a baseline
    from a handful of samples has limits so wide it can never alarm.
    """
    actor = require_actor(actor)
    start_iso, end_iso = specs.require_date_range(window_start, window_end)
    plant, point, parameter, rows = _series(store, plant_code, point, parameter, start_iso, end_iso)
    values = [float(row["value"]) for row in rows]
    if len(values) < MIN_BASELINE_SAMPLES:
        raise invalid(
            "window", f"baseline needs at least {MIN_BASELINE_SAMPLES} samples, found {len(values)}"
        )
    centre = mean(values)
    spread = sample_stddev(values)
    with store.transaction():
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO spc_baselines (plant_code, point, parameter, mean_value,"
            " stddev_value, sample_count, window_start, window_end, set_by,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (plant_code, point, parameter) DO UPDATE SET"
            " mean_value = excluded.mean_value, stddev_value = excluded.stddev_value,"
            " sample_count = excluded.sample_count, window_start = excluded.window_start,"
            " window_end = excluded.window_end, set_by = excluded.set_by,"
            " updated_at = excluded.updated_at",
            (
                plant["code"],
                point,
                parameter,
                centre,
                spread,
                len(values),
                start_iso,
                end_iso,
                actor,
                now,
                now,
            ),
        )
        store.audit(
            actor,
            "spc_baseline",
            "plant",
            str(plant["code"]),
            f"{point}/{parameter} mean={centre:.4g} sd={spread:.4g} n={len(values)}",
        )
    return get_baseline(store, str(plant["code"]), point, parameter)


def get_baseline(store: Store, plant_code: str, point: str, parameter: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    row = store.query_one(
        "SELECT * FROM spc_baselines WHERE plant_code = ? AND point = ? AND parameter = ?",
        (plant["code"], point, parameter),
    )
    if row is None:
        raise not_found("SPC baseline", f"{plant['code']}/{point}/{parameter}")
    row["upper_control_limit"] = round(float(row["mean_value"]) + 3 * float(row["stddev_value"]), 6)
    row["lower_control_limit"] = round(float(row["mean_value"]) - 3 * float(row["stddev_value"]), 6)
    return row


def list_baselines(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM spc_baselines WHERE (? IS NULL OR plant_code = ?)"
        " ORDER BY plant_code, point, parameter",
        (plant, plant),
    )


def chart_against_baseline(
    store: Store,
    plant_code: str,
    point: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Chart a later window against the frozen baseline limits."""
    baseline = get_baseline(store, plant_code, point, parameter)
    chart = control_chart(
        store,
        plant_code,
        point,
        parameter,
        since,
        until,
        centre=float(baseline["mean_value"]),
        spread=float(baseline["stddev_value"]),
    )
    chart["baseline"] = baseline
    if chart["samples"]:
        shift = float(chart["mean"]) - float(baseline["mean_value"])
        chart["mean_shift"] = round(shift, 6)
        chart["mean_shift_sigma"] = (
            round(shift / float(baseline["stddev_value"]), 3)
            if float(baseline["stddev_value"])
            else None
        )
    return chart


def capability(
    store: Store,
    plant_code: str,
    point: str,
    parameter: str,
    upper_limit: float,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Process capability against an upper specification (permit) limit.

    Cpu above 1.33 is the usual "capable" bar; the expected breach
    rate assumes approximate normality and is labelled as such.
    """
    limit = specs.require_non_negative(upper_limit, "upper_limit")
    plant, point, parameter, rows = _series(store, plant_code, point, parameter, since, until)
    values = [float(row["value"]) for row in rows]
    if len(values) < 2:
        raise invalid("window", "capability needs at least two samples")
    centre = mean(values)
    spread = sample_stddev(values)
    above = sum(1 for value in values if value > limit)
    if spread > 0:
        cpu = (limit - centre) / (3 * spread)
        expected_ppm = round((1.0 - normal_cdf((limit - centre) / spread)) * 1_000_000, 1)
    else:
        cpu = None
        expected_ppm = 0.0 if centre <= limit else 1_000_000.0
    return {
        "plant_code": plant["code"],
        "point": point,
        "parameter": parameter,
        "upper_limit": limit,
        "samples": len(values),
        "mean": round(centre, 6),
        "stddev": round(spread, 6),
        "cpu": round(cpu, 4) if cpu is not None else None,
        "capable": cpu is not None and cpu >= 1.33,
        "observed_above_limit": above,
        "observed_above_pct": round(100.0 * above / len(values), 2),
        "expected_breach_ppm_normal": expected_ppm,
        "p95": round(percentile(values, 95), 6),
        "headroom": round(limit - centre, 6),
        "headroom_sigma": round((limit - centre) / spread, 3) if spread else None,
    }
