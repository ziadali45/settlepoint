"""Chlorination disinfection credit from CT, dose and residual.

Disinfection credit is the product of free residual and contact
time (CT, mg.min/L), but the CT needed for the same kill rises as
water gets colder and as pH pushes free chlorine from HOCl toward
the far weaker OCl-. The required-CT model here is stated, not
hidden: 30 mg.min/L at 20 C and pH 7.5, doubling for every 10 C
colder, and scaled by the HOCl fraction relative to pH 7.5 using
pKa 7.5. A day is compliant only when achieved CT meets the
adjusted requirement and any dechlorinated residual stays at or
below 0.1 mg/L, so overdosing past the discharge point is named
as plainly as under-disinfecting.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

BASE_REQUIRED_CT = 30.0
BASE_TEMPERATURE_C = 20.0
HOCL_PKA = 7.5
DECHLOR_LIMIT_MG_L = 0.1


def _hocl_fraction(ph: float) -> float:
    return float(1.0 / (1.0 + 10.0 ** (ph - HOCL_PKA)))


def required_ct(temperature_c: float, ph: float) -> float:
    """Stated required-CT model, adjusted for temperature and pH."""
    temperature_factor = 2.0 ** ((BASE_TEMPERATURE_C - temperature_c) / 10.0)
    ph_factor = _hocl_fraction(7.5) / _hocl_fraction(ph)
    return float(BASE_REQUIRED_CT * temperature_factor * ph_factor)


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    residual = float(row["residual_mg_l"])
    achieved = residual * float(row["contact_minutes"])
    required = required_ct(float(row["temperature_c"]), float(row["ph"]))
    dechlor = row["dechlor_residual_mg_l"]
    problems = []
    if achieved < required:
        problems.append("ct_below_required")
    if dechlor is not None and float(dechlor) > DECHLOR_LIMIT_MG_L:
        problems.append("dechlor_residual_high")
    return {
        "achieved_ct": round(achieved, 1),
        "required_ct": round(required, 1),
        "ct_ratio": round(achieved / required, 3),
        "chlorine_demand_mg_l": round(float(row["dose_mg_l"]) - residual, 3),
        "chlorine_kg_per_day": round(float(row["dose_mg_l"]) * float(row["flow_m3d"]) / 1000.0, 2),
        "problems": problems,
        "compliant": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    dose_mg_l: float,
    residual_mg_l: float,
    contact_minutes: float,
    flow_m3d: float,
    *,
    temperature_c: float = 20.0,
    ph: float = 7.5,
    dechlor_residual_mg_l: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    dose = specs.require_non_negative(dose_mg_l, "dose_mg_l")
    residual = specs.require_non_negative(residual_mg_l, "residual_mg_l")
    if residual > dose:
        raise invalid("residual_mg_l", "free residual cannot exceed the applied dose")
    contact = specs.require_positive(contact_minutes, "contact_minutes")
    flow = specs.require_non_negative(flow_m3d, "flow_m3d")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    ph_value = specs.require_non_negative(ph, "ph")
    if ph_value > 14.0:
        raise invalid("ph", "must be between 0 and 14")
    dechlor = (
        None
        if dechlor_residual_mg_l is None
        else specs.require_non_negative(dechlor_residual_mg_l, "dechlor_residual_mg_l")
    )
    values: dict[str, Any] = {
        "dose_mg_l": dose,
        "residual_mg_l": residual,
        "contact_minutes": contact,
        "flow_m3d": flow,
        "temperature_c": temperature,
        "ph": ph_value,
        "dechlor_residual_mg_l": dechlor,
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "chlorination_readings",
            "chlorination reading",
            str(plant["code"]),
            "read_on",
            day,
            values,
        )
        store.audit(actor, "record", "chlorination", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT * FROM chlorination_readings WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(row)} for row in rows]


def chlorination_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """CT compliance, chlorine use and worst day over a period."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]), since, until)
    compliant = [day for day in days if day["compliant"]]
    ratios = [float(day["ct_ratio"]) for day in days]
    return {
        "plant_code": plant["code"],
        "days": len(days),
        "compliant_days": len(compliant),
        "compliance_pct": round(100.0 * len(compliant) / len(days), 1) if days else None,
        "mean_ct_ratio": round(sum(ratios) / len(ratios), 3) if ratios else None,
        "worst_day": min(days, key=lambda day: float(day["ct_ratio"]))["read_on"] if days else None,
        "chlorine_kg": round(sum(float(day["chlorine_kg_per_day"]) for day in days), 2),
        "mean_demand_mg_l": round(
            sum(float(day["chlorine_demand_mg_l"]) for day in days) / len(days), 3
        )
        if days
        else None,
        "ct_shortfall_days": [
            day["read_on"] for day in days if "ct_below_required" in day["problems"]
        ],
        "dechlor_breach_days": [
            day["read_on"] for day in days if "dechlor_residual_high" in day["problems"]
        ],
        "required_ct_model": (
            "30 mg.min/L at 20 C and pH 7.5, doubling per 10 C colder,"
            " scaled by HOCl fraction (pKa 7.5)"
        ),
        "partial": not days,
    }


def chlorination_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly CT compliance and chlorine use."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]))
    months: dict[str, list[dict[str, Any]]] = {}
    for day in days:
        months.setdefault(str(day["read_on"])[:7], []).append(day)
    entries = [
        {
            "month": month,
            "days": len(rows),
            "compliant_days": sum(1 for row in rows if row["compliant"]),
            "compliance_pct": round(
                100.0 * sum(1 for row in rows if row["compliant"]) / len(rows), 1
            ),
            "mean_ct_ratio": round(sum(float(row["ct_ratio"]) for row in rows) / len(rows), 3),
            "chlorine_kg": round(sum(float(row["chlorine_kg_per_day"]) for row in rows), 2),
        }
        for month, rows in sorted(months.items())
    ]
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by CT compliance over a shared period."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        chlorination_summary(store, str(plant["code"]), start, end)
        for plant in plants.list_plants(store)
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (
            summary["compliance_pct"] is None,
            -(summary["compliance_pct"] or 0.0),
        ),
    )
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "best_compliance": ranked[0]["plant_code"]
        if ranked and ranked[0]["compliance_pct"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def dose_for_target(
    target_residual_mg_l: float, demand_mg_l: float, contact_minutes: float
) -> dict[str, Any]:
    """Dose needed for a target residual, and the CT it would earn."""
    residual = specs.require_non_negative(target_residual_mg_l, "target_residual_mg_l")
    demand = specs.require_non_negative(demand_mg_l, "demand_mg_l")
    contact = specs.require_positive(contact_minutes, "contact_minutes")
    if not math.isfinite(residual + demand + contact):
        raise invalid("dose", "inputs must be finite")
    return {
        "target_residual_mg_l": residual,
        "demand_mg_l": demand,
        "dose_mg_l": round(residual + demand, 3),
        "achieved_ct": round(residual * contact, 1),
        "contact_minutes": contact,
    }
