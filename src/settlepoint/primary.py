"""Primary settlement performance and sludge withdrawal.

Every kilogram captured here is load the aeration basins never
see. Overflow rate, retention, TSS/BOD removal and solids
withdrawn are tracked together, separating poor capture from
poor withdrawal.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

TANK_STATUSES = ("in_service", "standby", "out_of_service")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "out_of_service"),
    "standby": ("in_service", "out_of_service"),
    "out_of_service": ("standby",),
}
MIN_RETENTION_HOURS = 1.0


def create_tank(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    surface_area_m2: float,
    *,
    volume_m3: float | None = None,
    max_sor_m_h: float = 2.0,
    min_tss_removal_pct: float = 50.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    area = specs.require_positive(surface_area_m2, "surface_area_m2")
    volume = None if volume_m3 is None else specs.require_positive(volume_m3, "volume_m3")
    sor = specs.require_positive(max_sor_m_h, "max_sor_m_h")
    removal = specs.require_non_negative(min_tss_removal_pct, "min_tss_removal_pct")
    if removal > 100.0:
        removal = 100.0
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("primary_tanks", code):
            raise duplicate("primary tank", code)
        store.execute(
            "INSERT INTO primary_tanks (code, plant_code, name, surface_area_m2,"
            " volume_m3, max_sor_m_h, min_tss_removal_pct, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                area,
                volume,
                sor,
                removal,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "primary_tank", code, str(plant["code"]))
    return get_tank(store, code)


def get_tank(store: Store, code: str) -> dict[str, Any]:
    tank = store.fetch_code("primary_tanks", "primary tank", code)
    latest = store.query_one(
        "SELECT * FROM primary_tank_readings WHERE tank_code = ? ORDER BY read_on DESC LIMIT 1",
        (tank["code"],),
    )
    return {
        **tank,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_tss_removal_pct": (_verdict(tank, latest)["tss_removal_pct"] if latest else None),
    }


def list_tanks(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "primary_tanks", "plant_code, code", plant_code, status, TANK_STATUSES
    )
    return [get_tank(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, TANK_STATUSES, "status")
    with store.transaction():
        tank = store.fetch_code("primary_tanks", "primary tank", code)
        specs.require_transition("primary tank", TRANSITIONS, str(tank["status"]), target)
        store.execute("UPDATE primary_tanks SET status = ? WHERE code = ?", (target, tank["code"]))
        store.audit(actor, "status", "primary_tank", str(tank["code"]), target)
    return get_tank(store, str(tank["code"]))


def _removal(influent: Any, effluent: Any) -> float | None:
    if influent is None or effluent is None or float(influent) <= 0:
        return None
    return ranking.pct(float(influent) - float(effluent), float(influent))


def _verdict(tank: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    flow_h = float(row["flow_m3d"]) / 24.0
    sor = flow_h / float(tank["surface_area_m2"])
    volume = tank["volume_m3"]
    retention = float(volume) / flow_h if volume is not None and flow_h else None
    tss_removal = _removal(row["influent_tss_mg_l"], row["effluent_tss_mg_l"])
    captured_kg = None
    if row["influent_tss_mg_l"] is not None and row["effluent_tss_mg_l"] is not None:
        captured_kg = round(
            float(row["flow_m3d"])
            * (float(row["influent_tss_mg_l"]) - float(row["effluent_tss_mg_l"]))
            / 1000.0,
            1,
        )
    withdrawn_kg = None
    if row["sludge_solids_pct"] is not None:
        withdrawn_kg = round(
            float(row["sludge_withdrawn_m3"]) * float(row["sludge_solids_pct"]) * 10.0, 1
        )
    problems: list[str] = []
    if sor > float(tank["max_sor_m_h"]):
        problems.append("surface_overflow_rate_high")
    if retention is not None and retention < MIN_RETENTION_HOURS:
        problems.append("retention_time_short")
    if tss_removal is not None and tss_removal < float(tank["min_tss_removal_pct"]):
        problems.append("tss_removal_low")
    if (
        captured_kg is not None
        and withdrawn_kg is not None
        and captured_kg > 0
        and withdrawn_kg < 0.5 * captured_kg
    ):
        problems.append("sludge_withdrawal_lagging_capture")
    return {
        "sor_m_h": round(sor, 3),
        "retention_hours": round(retention, 2) if retention is not None else None,
        "tss_removal_pct": tss_removal,
        "bod_removal_pct": _removal(row["influent_bod_mg_l"], row["effluent_bod_mg_l"]),
        "solids_captured_kg": captured_kg,
        "solids_withdrawn_kg": withdrawn_kg,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    tank_code: str,
    read_on: str,
    flow_m3d: float,
    *,
    influent_tss_mg_l: float | None = None,
    effluent_tss_mg_l: float | None = None,
    influent_bod_mg_l: float | None = None,
    effluent_bod_mg_l: float | None = None,
    sludge_withdrawn_m3: float = 0.0,
    sludge_solids_pct: float | None = None,
    blanket_depth_m: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "flow_m3d": specs.require_non_negative(flow_m3d, "flow_m3d"),
        "sludge_withdrawn_m3": specs.require_non_negative(
            sludge_withdrawn_m3, "sludge_withdrawn_m3"
        ),
    }
    optional = {
        "influent_tss_mg_l": influent_tss_mg_l,
        "effluent_tss_mg_l": effluent_tss_mg_l,
        "influent_bod_mg_l": influent_bod_mg_l,
        "effluent_bod_mg_l": effluent_bod_mg_l,
        "sludge_solids_pct": sludge_solids_pct,
        "blanket_depth_m": blanket_depth_m,
    }
    for name, value in optional.items():
        values[name] = None if value is None else specs.require_non_negative(value, name)
    with store.transaction():
        tank = store.fetch_code("primary_tanks", "primary tank", tank_code)
        if tank["status"] == "out_of_service":
            raise conflict("an out-of-service primary tank cannot record flow")
        existing = store.query_one(
            "SELECT 1 AS x FROM primary_tank_readings WHERE tank_code = ? AND read_on = ?",
            (tank["code"], day),
        )
        if existing is not None:
            raise duplicate("primary reading", f"{tank['code']}/{day}")
        store.execute(
            "INSERT INTO primary_tank_readings (tank_code, read_on, flow_m3d,"
            " influent_tss_mg_l, effluent_tss_mg_l, influent_bod_mg_l,"
            " effluent_bod_mg_l, sludge_withdrawn_m3, sludge_solids_pct,"
            " blanket_depth_m, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tank["code"],
                day,
                values["flow_m3d"],
                values["influent_tss_mg_l"],
                values["effluent_tss_mg_l"],
                values["influent_bod_mg_l"],
                values["effluent_bod_mg_l"],
                values["sludge_withdrawn_m3"],
                values["sludge_solids_pct"],
                values["blanket_depth_m"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "primary_tank", str(tank["code"]), day)
    row = {"tank_code": tank["code"], "read_on": day, **values}
    return {**row, **_verdict(tank, row)}


def list_readings(
    store: Store, tank_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    tank = store.fetch_code("primary_tanks", "primary tank", tank_code)
    rows = store.query_all(
        "SELECT * FROM primary_tank_readings WHERE tank_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (tank["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(tank, row)} for row in rows]


def tank_summary(
    store: Store, tank_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Removal averages, solids captured/withdrawn, problem days."""
    tank = get_tank(store, tank_code)
    days = list_readings(store, str(tank["code"]), since, until)
    return {
        "tank_code": tank["code"],
        "plant_code": tank["plant_code"],
        "status": tank["status"],
        "days": len(days),
        "mean_sor_m_h": ranking.mean(ranking.field_values(days, "sor_m_h"), 3),
        "mean_tss_removal_pct": ranking.mean(
            [float(day["tss_removal_pct"]) for day in days if day["tss_removal_pct"] is not None], 1
        ),
        "mean_bod_removal_pct": ranking.mean(
            [float(day["bod_removal_pct"]) for day in days if day["bod_removal_pct"] is not None], 1
        ),
        "solids_captured_kg": ranking.total(
            [day for day in days if day["solids_captured_kg"] is not None], "solids_captured_kg", 1
        ),
        "solids_withdrawn_kg": ranking.total(
            [day for day in days if day["solids_withdrawn_kg"] is not None],
            "solids_withdrawn_kg",
            1,
        ),
        "low_removal_days": ranking.problem_days(days, "tss_removal_low"),
        "withdrawal_lag_days": ranking.problem_days(days, "sludge_withdrawal_lagging_capture"),
        "partial": not days,
    }


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Hydraulic capacity of in-service primary tanks at peak flow."""
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    tanks = [
        item for item in list_tanks(store, str(plant["code"])) if item["status"] == "in_service"
    ]
    capacity = sum(
        float(item["surface_area_m2"]) * float(item["max_sor_m_h"]) * 24.0 for item in tanks
    )
    return {
        "plant_code": plant["code"],
        "in_service_tanks": len(tanks),
        "hydraulic_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "covers_peak": capacity >= peak,
        "partial": not tanks,
    }
