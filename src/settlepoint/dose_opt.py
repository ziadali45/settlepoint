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

from typing import Any

from settlepoint import chemicals, plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MIN_TRIALS_FOR_FIT = 3
OVER_DOSE_RATIO = 1.25
UNDER_DOSE_RATIO = 0.8


def _trial_verdict(row: Row, chemical: Row) -> Row:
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
    return {**row, **_trial_verdict(row, chemical)}


def _series_rows(
    store: Store,
    plant_code: str,
    chemical_code: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> tuple[Row, Row, list[Row]]:
    """Plant, chemical and their trial rows for one parameter, dated."""
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    param = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    rows = store.query_all(
        "SELECT * FROM dose_trials WHERE plant_code = ? AND chemical_code = ?"
        " AND parameter = ? AND (? IS NULL OR trialled_on >= ?)"
        " AND (? IS NULL OR trialled_on <= ?) ORDER BY trialled_on, code",
        (plant["code"], chemical["code"], param, *specs.optional_date_range(since, until)),
    )
    return plant, chemical, rows
