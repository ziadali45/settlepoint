"""UV disinfection dose, transmittance and lamp availability.

UV only disinfects while dose, water clarity and lamp count hold
together: a fouled sleeve or low UVT quietly cuts delivered dose
even with every lamp lit. Daily readings are judged against stated
targets — dose at or above the validated target, UVT at or above
the design minimum — and the summary names the days that failed
and whether flow, clarity or lamps explain them.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

DEFAULT_TARGET_DOSE_MJ_CM2 = 30.0
DEFAULT_MIN_UVT_PCT = 55.0


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    flow_m3d: float,
    uvt_pct: float,
    dose_mj_cm2: float,
    lamps_on: int,
    lamps_total: int,
    *,
    lamp_power_kw: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    flow = specs.require_non_negative(flow_m3d, "flow_m3d")
    if uvt_pct <= 0 or uvt_pct > 100:
        raise invalid("uvt_pct", "must be between 0 and 100")
    dose = specs.require_non_negative(dose_mj_cm2, "dose_mj_cm2")
    for value, field in ((lamps_on, "lamps_on"), (lamps_total, "lamps_total")):
        if isinstance(value, bool) or not isinstance(value, int):
            raise invalid(field, "must be a whole number")
    if lamps_total < 1:
        raise invalid("lamps_total", "must be at least 1")
    if lamps_on < 0 or lamps_on > lamps_total:
        raise invalid("lamps_on", "must be between 0 and lamps_total")
    power = specs.require_non_negative(lamp_power_kw, "lamp_power_kw")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM uv_readings WHERE plant_code = ? AND read_on = ?",
            (plant["code"], day),
        )
        if existing is not None:
            raise duplicate("UV reading", f"{plant['code']}/{day}")
        store.execute(
            "INSERT INTO uv_readings (plant_code, read_on, flow_m3d, uvt_pct,"
            " dose_mj_cm2, lamps_on, lamps_total, lamp_power_kw, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plant["code"],
                day,
                flow,
                uvt_pct,
                dose,
                lamps_on,
                lamps_total,
                power,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "uv", str(plant["code"]), f"{day} dose {dose:g}")
    return {
        "plant_code": plant["code"],
        "read_on": day,
        "flow_m3d": flow,
        "uvt_pct": uvt_pct,
        "dose_mj_cm2": dose,
        "lamps_on": lamps_on,
        "lamps_total": lamps_total,
        "lamp_power_kw": power,
    }


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM uv_readings WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )


def uv_summary(
    store: Store,
    plant_code: str,
    since: str | None = None,
    until: str | None = None,
    *,
    target_dose_mj_cm2: float = DEFAULT_TARGET_DOSE_MJ_CM2,
    min_uvt_pct: float = DEFAULT_MIN_UVT_PCT,
) -> dict[str, Any]:
    """Dose compliance with the likely cause of each failing day."""
    target = specs.require_positive(target_dose_mj_cm2, "target_dose_mj_cm2")
    if min_uvt_pct <= 0 or min_uvt_pct > 100:
        raise invalid("min_uvt_pct", "must be between 0 and 100")
    plant = plants.get_plant(store, plant_code)
    rows = list(reversed(list_readings(store, str(plant["code"]), since, until)))
    days = []
    for row in rows:
        dose = float(row["dose_mj_cm2"])
        uvt = float(row["uvt_pct"])
        availability = 100.0 * int(row["lamps_on"]) / int(row["lamps_total"])
        causes = []
        if dose < target:
            causes.append("dose_below_target")
        if uvt < min_uvt_pct:
            causes.append("low_uvt")
        if availability < 100.0:
            causes.append("lamps_out")
        days.append(
            {
                "read_on": row["read_on"],
                "flow_m3d": row["flow_m3d"],
                "uvt_pct": uvt,
                "dose_mj_cm2": dose,
                "lamp_availability_pct": round(availability, 1),
                "compliant": dose >= target and uvt >= min_uvt_pct,
                "causes": causes,
            }
        )
    compliant = [day for day in days if day["compliant"]]
    failing = [day for day in days if not day["compliant"]]
    energy_kwh = sum(float(row["lamp_power_kw"]) * 24.0 for row in rows)
    treated_m3 = sum(float(row["flow_m3d"]) for row in rows)
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        "target_dose_mj_cm2": target,
        "min_uvt_pct": min_uvt_pct,
        "days": days,
        "readings": len(days),
        "compliant_days": len(compliant),
        "compliance_pct": round(100.0 * len(compliant) / len(days), 1) if days else None,
        "min_dose_mj_cm2": min((float(d["dose_mj_cm2"]) for d in days), default=None),
        "mean_uvt_pct": round(sum(float(d["uvt_pct"]) for d in days) / len(days), 1)
        if days
        else None,
        "failing_days": failing,
        "kwh_per_m3_treated": round(energy_kwh / treated_m3, 5)
        if treated_m3 and energy_kwh
        else None,
        "partial": not days,
    }
