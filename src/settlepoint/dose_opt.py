"""Chemical dosing optimisation from dated dose-response trials.

Each trial pairs an applied dose with the influent and effluent
concentration of one parameter at a stated flow and temperature.
Removal follows a diminishing-returns (saturating) curve in dose,
fitted by least squares in pure Python: doubling a dose that is
already near saturation buys little extra removal, and the
recommendation says so instead of extrapolating a straight line.
Costs use the chemical catalogue unit cost and are only stated
when that unit is kilograms; anything else is reported unknown
rather than silently converted.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import chemicals, plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MIN_TRIALS_FOR_FIT = 3
OVER_DOSE_RATIO = 1.25
UNDER_DOSE_RATIO = 0.8


def trial_verdict(row: Row, chemical: Row) -> Row:
    """Derived removal, mass and cost figures for one trial row."""
    flow = float(row["flow_m3d"])
    dose = float(row["dose_mg_l"])
    influent = float(row["influent_mg_l"])
    effluent = float(row["effluent_mg_l"])
    removed_kg = flow * (influent - effluent) / 1000.0
    chemical_kg = flow * dose / 1000.0
    unit_cost = int(chemical["unit_cost_cents"])
    cost_known = chemical["unit"] == "kg" and unit_cost > 0
    cost_cents = round(chemical_kg * unit_cost) if cost_known else None
    problems: list[str] = []
    if effluent > influent:
        problems.append("negative_removal")
    if dose == 0 and effluent < influent:
        problems.append("removal_without_dose")
    if dose > 0 and effluent >= influent:
        problems.append("dose_without_removal")
    return {
        "removal_pct": ranking.pct(influent - effluent, influent),
        "removed_kg": round(removed_kg, 3),
        "chemical_kg": round(chemical_kg, 3),
        "chemical_cost_cents": cost_cents,
        "cost_per_kg_removed_cents": (
            round(cost_cents / removed_kg, 2) if cost_cents is not None and removed_kg > 0 else None
        ),
        "problems": problems,
    }


def record_trial(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    chemical_code: str,
    parameter: str,
    trialled_on: str,
    dose_mg_l: float,
    flow_m3d: float,
    influent_mg_l: float,
    effluent_mg_l: float,
    *,
    temperature_c: float = 15.0,
    note: str = "",
) -> Row:
    """Record one dated dose-response trial; verdict merged in."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    day = specs.parse_date(trialled_on, "trialled_on").isoformat()
    dose = specs.require_non_negative(dose_mg_l, "dose_mg_l")
    flow = specs.require_positive(flow_m3d, "flow_m3d")
    influent = specs.require_positive(influent_mg_l, "influent_mg_l")
    effluent = specs.require_non_negative(effluent_mg_l, "effluent_mg_l")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        chemical = chemicals.get_chemical(store, chemical_code)
        if store.exists("dose_trials", code):
            raise duplicate("dose trial", code)
        store.execute(
            "INSERT INTO dose_trials (code, plant_code, chemical_code, parameter,"
            " trialled_on, dose_mg_l, flow_m3d, influent_mg_l, effluent_mg_l,"
            " temperature_c, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                chemical["code"],
                parameter,
                day,
                dose,
                flow,
                influent,
                effluent,
                temperature,
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "dose_trial", code, f"{plant['code']}/{chemical['code']}")
    row = store.fetch_code("dose_trials", "dose trial", code)
    return {**row, **trial_verdict(row, chemical)}


def series_rows(
    store: Store,
    plant_code: str,
    chemical_code: str,
    parameter_name: str,
    *,
    since: str | None = None,
    until: str | None = None,
) -> tuple[Row, Row, list[Row]]:
    """Plant, chemical and their trial rows for one parameter, dated."""
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    param = specs.require_choice(parameter_name, specs.PARAMETERS, "parameter")
    rows = store.query_all(
        "SELECT * FROM dose_trials WHERE plant_code = ? AND chemical_code = ?"
        " AND parameter = ? AND (? IS NULL OR trialled_on >= ?)"
        " AND (? IS NULL OR trialled_on <= ?) ORDER BY trialled_on, code",
        (plant["code"], chemical["code"], param, *specs.optional_date_range(since, until)),
    )
    return plant, chemical, rows


def list_trials(
    store: Store,
    plant_code: str | None = None,
    chemical_code: str | None = None,
    parameter: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Trials matching the optional filters, verdict merged into each."""
    plant = specs.optional_code(plant_code, "plant")
    chemical = specs.optional_code(chemical_code, "chemical")
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    rows = store.query_all(
        "SELECT t.*, c.unit AS chemical_unit, c.unit_cost_cents FROM dose_trials t"
        " JOIN chemicals c ON c.code = t.chemical_code"
        " WHERE (? IS NULL OR t.plant_code = ?) AND (? IS NULL OR t.chemical_code = ?)"
        " AND (? IS NULL OR t.parameter = ?)"
        " AND (? IS NULL OR t.trialled_on >= ?) AND (? IS NULL OR t.trialled_on <= ?)"
        " ORDER BY t.trialled_on, t.code",
        (plant, plant, chemical, chemical, param, param, *specs.optional_date_range(since, until)),
    )
    dressed = []
    for row in rows:
        catalogue = {
            "unit": row.pop("chemical_unit"),
            "unit_cost_cents": row.pop("unit_cost_cents"),
        }
        dressed.append({**row, **trial_verdict(row, catalogue)})
    return dressed


def removal_points(rows: list[Row]) -> list[tuple[float, float]]:
    """(dose, removal fraction) pairs the curve can honestly use.

    Zero-dose and negative-removal trials stay visible in listings
    but cannot identify a dose response, so they are excluded here
    and counted by the caller.
    """
    points = []
    for row in rows:
        dose, influent, effluent = (
            float(row[k]) for k in ("dose_mg_l", "influent_mg_l", "effluent_mg_l")
        )
        if dose > 0 and effluent <= influent:
            points.append((dose, (influent - effluent) / influent))
    return points


def fit_curve(points: list[tuple[float, float]]) -> Row | None:
    """Least-squares saturating curve r(d) = Rmax * d / (K + d).

    For a fixed half-saturation K the best Rmax is a one-parameter
    linear least-squares solution, so the search is a deterministic
    grid over log K with successive refinement around the winner.
    """
    doses = [dose for dose, _ in points]
    if len(points) < MIN_TRIALS_FOR_FIT or len(set(doses)) < 2:
        return None

    def best_for(k_value: float) -> tuple[float, float]:
        basis = [dose / (k_value + dose) for dose in doses]
        denom = sum(b * b for b in basis)
        r_max = sum(b * r for b, (_, r) in zip(basis, points, strict=True)) / denom
        r_max = min(max(r_max, 0.01), 1.0)
        sse = sum((r - r_max * b) ** 2 for b, (_, r) in zip(basis, points, strict=True))
        return sse, r_max

    low, high = math.log10(min(doses) / 100.0), math.log10(max(doses) * 100.0)
    winner = (float("inf"), 0.0, 0.0)
    for _round in range(4):
        step = (high - low) / 40.0
        for index in range(41):
            k_value = 10.0 ** (low + step * index)
            sse, r_max = best_for(k_value)
            if sse < winner[0]:
                winner = (sse, k_value, r_max)
        centre = math.log10(winner[1])
        low, high = centre - step, centre + step
    sse, k_value, r_max = winner
    mean_r = sum(r for _, r in points) / len(points)
    ss_tot = sum((r - mean_r) ** 2 for _, r in points)
    r_squared = 1.0 - sse / ss_tot if ss_tot > 0 else (1.0 if sse == 0 else 0.0)
    return {
        "max_removal_pct": round(100.0 * r_max, 2),
        "half_saturation_mg_l": round(k_value, 4),
        "r_squared": round(r_squared, 4),
        "rmse_pct_points": round(100.0 * math.sqrt(sse / len(points)), 2),
        "_r_max": r_max,
        "_k": k_value,
    }


def confidence_grade(trials_used: int, distinct_doses: int, r_squared: float | None) -> str:
    if r_squared is None:
        return "low"
    if trials_used >= 6 and distinct_doses >= 4 and r_squared >= 0.8:
        return "high"
    if trials_used >= 4 and distinct_doses >= 3 and r_squared >= 0.5:
        return "medium"
    return "low"


def fit_response(
    store: Store,
    plant_code: str,
    chemical_code: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> Row:
    """Fitted dose-response curve for one plant/chemical/parameter."""
    plant, chemical, rows = series_rows(
        store, plant_code, chemical_code, parameter, since=since, until=until
    )
    points = removal_points(rows)
    fit = fit_curve(points)
    distinct = len({dose for dose, _ in points})
    confidence = confidence_grade(len(points), distinct, fit["r_squared"] if fit else None)
    payload: Row = {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "parameter": parameter.strip().lower(),
        "trials": len(rows),
        "trials_used": len(points),
        "trials_excluded": len(rows) - len(points),
        "distinct_doses": distinct,
        "dose_range_mg_l": [
            min((d for d, _ in points), default=None),
            max((d for d, _ in points), default=None),
        ],
        "mean_temperature_c": ranking.mean(ranking.field_values(rows, "temperature_c"), 1),
        "confidence": confidence,
        "partial": fit is None or confidence == "low",
    }
    if fit is not None:
        payload.update({key: value for key, value in fit.items() if not key.startswith("_")})
        payload["curve"] = [
            {
                "dose_mg_l": dose,
                "predicted_removal_pct": round(
                    100.0 * fit["_r_max"] * dose / (fit["_k"] + dose), 2
                ),
            }
            for dose in sorted({dose for dose, _ in points})
        ]
    return payload
