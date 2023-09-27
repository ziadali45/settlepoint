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
