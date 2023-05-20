"""Flow-proportional dosing control checks.

A dosing target states the intended dose in mg/L for a chemical at a
plant. The check compares, per day, the quantity actually dosed
(stock movements of kind ``dosing``, dated by when they were
recorded) with the flow-proportional expectation:
``flow_m3 * target_mg_per_l / 1000`` kilograms. Days without a flow
reading are reported as unassessed rather than assumed compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import chemicals, plants, specs
from settlepoint.errors import not_found
from settlepoint.store import Store, require_actor


def set_dosing_target(
    store: Store,
    actor: str | None,
    plant_code: str,
    chemical_code: str,
    target_mg_per_l: float,
    tolerance_pct: float = 10.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    target = specs.require_positive(target_mg_per_l, "target_mg_per_l")
    tolerance = specs.require_non_negative(tolerance_pct, "tolerance_pct")
    with store.transaction():
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO dosing_targets (plant_code, chemical_code, target_mg_per_l,"
            " tolerance_pct, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (plant_code, chemical_code) DO UPDATE SET"
            " target_mg_per_l = excluded.target_mg_per_l,"
            " tolerance_pct = excluded.tolerance_pct, updated_at = excluded.updated_at",
            (plant["code"], chemical["code"], target, tolerance, now, now),
        )
        store.audit(actor, "dosing_target_set", "plant", str(plant["code"]), str(chemical["code"]))
    return get_dosing_target(store, str(plant["code"]), str(chemical["code"]))


def get_dosing_target(store: Store, plant_code: str, chemical_code: str) -> dict[str, Any]:
    row = store.query_one(
        "SELECT plant_code, chemical_code, target_mg_per_l, tolerance_pct, updated_at"
        " FROM dosing_targets WHERE plant_code = ? AND chemical_code = ?",
        (specs.require_code(plant_code, "plant"), specs.require_code(chemical_code, "chemical")),
    )
    if row is None:
        raise not_found("dosing_target", f"{plant_code}/{chemical_code}")
    return row


def list_dosing_targets(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT plant_code, chemical_code, target_mg_per_l, tolerance_pct, updated_at"
        " FROM dosing_targets WHERE (? IS NULL OR plant_code = ?)"
        " ORDER BY plant_code, chemical_code",
        (plant, plant),
    )


def dosing_check(
    store: Store, plant_code: str, chemical_code: str, since: str, until: str
) -> dict[str, Any]:
    target = get_dosing_target(store, plant_code, chemical_code)
    start, end = specs.require_date_range(since, until)
    rows = store.query_all(
        "WITH days AS ("
        " SELECT date(m.created_at) AS day, -SUM(m.delta) AS dosed_kg"
        " FROM chemical_movements m"
        " WHERE m.plant_code = ? AND m.chemical_code = ? AND m.reason = 'dosing'"
        " AND date(m.created_at) BETWEEN ? AND ? GROUP BY date(m.created_at)"
        ")"
        " SELECT d.day, d.dosed_kg, f.flow_m3 FROM days d"
        " LEFT JOIN flow_readings f"
        " ON f.plant_code = ? AND f.reading_date = d.day ORDER BY d.day",
        (target["plant_code"], target["chemical_code"], start, end, target["plant_code"]),
    )
    days = []
    breaches = 0
    for row in rows:
        expected = (
            round(float(row["flow_m3"]) * float(target["target_mg_per_l"]) / 1000.0, 3)
            if row["flow_m3"] is not None
            else None
        )
        variance = (
            round((float(row["dosed_kg"]) - expected) / expected * 100.0, 2) if expected else None
        )
        breach = variance is not None and abs(variance) > float(target["tolerance_pct"])
        breaches += 1 if breach else 0
        days.append(
            {
                "date": row["day"],
                "dosed_kg": round(float(row["dosed_kg"]), 3),
                "flow_m3": row["flow_m3"],
                "expected_kg": expected,
                "variance_pct": variance,
                "breach": breach,
            }
        )
    return {
        "plant_code": target["plant_code"],
        "chemical_code": target["chemical_code"],
        "target_mg_per_l": target["target_mg_per_l"],
        "tolerance_pct": target["tolerance_pct"],
        "since": start,
        "until": end,
        "days": days,
        "breach_days": breaches,
        "unassessed_days": sum(1 for day in days if day["expected_kg"] is None),
    }
