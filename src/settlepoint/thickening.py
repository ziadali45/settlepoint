"""Sludge thickening performance and polymer efficiency.

Thickening decides how much water the digesters and dewatering
plant must handle. Feed and thickened solids, capture across
the unit and polymer dose per tonne of dry solids are tracked
together, so a thick product bought with excessive polymer or
lost to supernatant is visible as such.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

THICKENER_KINDS = ("gravity", "gravity_belt", "rotary_drum", "daf")
THICKENER_STATUSES = ("in_service", "standby", "out_of_service")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "out_of_service"),
    "standby": ("in_service", "out_of_service"),
    "out_of_service": ("standby",),
}
MAX_SUPERNATANT_TSS_MG_L = 500.0
MAX_POLYMER_KG_PER_TDS = 8.0


def create_thickener(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    *,
    kind: str = "gravity",
    surface_area_m2: float | None = None,
    max_solids_loading_kg_m2_d: float | None = None,
    target_thickened_pct: float = 5.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, THICKENER_KINDS, "kind")
    area = (
        None
        if surface_area_m2 is None
        else specs.require_positive(surface_area_m2, "surface_area_m2")
    )
    loading = (
        None
        if max_solids_loading_kg_m2_d is None
        else specs.require_positive(max_solids_loading_kg_m2_d, "max_solids_loading_kg_m2_d")
    )
    target = specs.require_positive(target_thickened_pct, "target_thickened_pct")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("thickeners", code):
            raise duplicate("thickener", code)
        store.execute(
            "INSERT INTO thickeners (code, plant_code, name, kind, surface_area_m2,"
            " max_solids_loading_kg_m2_d, target_thickened_pct, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                area,
                loading,
                target,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "thickener", code, str(plant["code"]))
    return get_thickener(store, code)


def get_thickener(store: Store, code: str) -> dict[str, Any]:
    unit = store.fetch_code("thickeners", "thickener", code)
    latest = store.query_one(
        "SELECT * FROM thickener_readings WHERE thickener_code = ? ORDER BY read_on DESC LIMIT 1",
        (unit["code"],),
    )
    return {
        **unit,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_thickened_pct": latest["thickened_solids_pct"] if latest else None,
    }


def list_thickeners(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "thickeners", "plant_code, code", plant_code, status, THICKENER_STATUSES
    )
    return [get_thickener(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, THICKENER_STATUSES, "status")
    with store.transaction():
        unit = store.fetch_code("thickeners", "thickener", code)
        specs.require_transition("thickener", TRANSITIONS, str(unit["status"]), target)
        store.execute("UPDATE thickeners SET status = ? WHERE code = ?", (target, unit["code"]))
        store.audit(actor, "status", "thickener", str(unit["code"]), target)
    return get_thickener(store, str(unit["code"]))


def _solids_kg(flow_m3d: float, solids_pct: float) -> float:
    return flow_m3d * solids_pct * 10.0


def _verdict(unit: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    feed_kg = _solids_kg(float(row["feed_flow_m3d"]), float(row["feed_solids_pct"]))
    thickened_kg = None
    if row["thickened_flow_m3d"] is not None and row["thickened_solids_pct"] is not None:
        thickened_kg = _solids_kg(
            float(row["thickened_flow_m3d"]), float(row["thickened_solids_pct"])
        )
    capture = ranking.pct(thickened_kg, feed_kg) if thickened_kg is not None else None
    polymer_rate = round(float(row["polymer_kg"]) / (feed_kg / 1000.0), 2) if feed_kg else None
    area = unit["surface_area_m2"]
    loading = round(feed_kg / float(area), 2) if area is not None else None
    problems: list[str] = []
    thickened_pct = row["thickened_solids_pct"]
    if thickened_pct is not None and float(thickened_pct) < float(unit["target_thickened_pct"]):
        problems.append("thickened_solids_below_target")
    supernatant = row["supernatant_tss_mg_l"]
    if supernatant is not None and float(supernatant) > MAX_SUPERNATANT_TSS_MG_L:
        problems.append("supernatant_tss_high")
    if polymer_rate is not None and polymer_rate > MAX_POLYMER_KG_PER_TDS:
        problems.append("polymer_dose_high")
    max_loading = unit["max_solids_loading_kg_m2_d"]
    if loading is not None and max_loading is not None and loading > float(max_loading):
        problems.append("solids_loading_high")
    if capture is not None and capture > 100.0:
        problems.append("capture_above_100_check_measurement")
    return {
        "feed_solids_kg": round(feed_kg, 1),
        "thickened_solids_kg": round(thickened_kg, 1) if thickened_kg is not None else None,
        "capture_pct": capture,
        "polymer_kg_per_tds": polymer_rate,
        "solids_loading_kg_m2_d": loading,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    thickener_code: str,
    read_on: str,
    feed_flow_m3d: float,
    feed_solids_pct: float,
    *,
    thickened_flow_m3d: float | None = None,
    thickened_solids_pct: float | None = None,
    supernatant_tss_mg_l: float | None = None,
    polymer_kg: float = 0.0,
    run_hours: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "feed_flow_m3d": specs.require_non_negative(feed_flow_m3d, "feed_flow_m3d"),
        "feed_solids_pct": specs.require_non_negative(feed_solids_pct, "feed_solids_pct"),
        "polymer_kg": specs.require_non_negative(polymer_kg, "polymer_kg"),
    }
    optional = {
        "thickened_flow_m3d": thickened_flow_m3d,
        "thickened_solids_pct": thickened_solids_pct,
        "supernatant_tss_mg_l": supernatant_tss_mg_l,
        "run_hours": run_hours,
    }
    for name, value in optional.items():
        values[name] = None if value is None else specs.require_non_negative(value, name)
    with store.transaction():
        unit = store.fetch_code("thickeners", "thickener", thickener_code)
        if unit["status"] == "out_of_service":
            raise conflict("an out-of-service thickener cannot record feed")
        existing = store.query_one(
            "SELECT 1 AS x FROM thickener_readings WHERE thickener_code = ? AND read_on = ?",
            (unit["code"], day),
        )
        if existing is not None:
            raise duplicate("thickener reading", f"{unit['code']}/{day}")
        store.execute(
            "INSERT INTO thickener_readings (thickener_code, read_on, feed_flow_m3d,"
            " feed_solids_pct, thickened_flow_m3d, thickened_solids_pct,"
            " supernatant_tss_mg_l, polymer_kg, run_hours, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                unit["code"],
                day,
                values["feed_flow_m3d"],
                values["feed_solids_pct"],
                values["thickened_flow_m3d"],
                values["thickened_solids_pct"],
                values["supernatant_tss_mg_l"],
                values["polymer_kg"],
                values["run_hours"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "thickener", str(unit["code"]), day)
    row = {"thickener_code": unit["code"], "read_on": day, **values}
    return {**row, **_verdict(unit, row)}


def list_readings(
    store: Store, thickener_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    unit = store.fetch_code("thickeners", "thickener", thickener_code)
    rows = store.query_all(
        "SELECT * FROM thickener_readings WHERE thickener_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (unit["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(unit, row)} for row in rows]


def thickener_summary(
    store: Store, thickener_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Capture, thickened solids and polymer efficiency."""
    unit = get_thickener(store, thickener_code)
    days = list_readings(store, str(unit["code"]), since, until)
    feed_kg = ranking.total(days, "feed_solids_kg", 1)
    polymer = ranking.total(days, "polymer_kg", 1)
    return {
        "thickener_code": unit["code"],
        "plant_code": unit["plant_code"],
        "status": unit["status"],
        "days": len(days),
        "feed_solids_kg": feed_kg,
        "thickened_solids_kg": ranking.total(
            [day for day in days if day["thickened_solids_kg"] is not None],
            "thickened_solids_kg",
            1,
        ),
        "mean_capture_pct": ranking.mean(
            [float(day["capture_pct"]) for day in days if day["capture_pct"] is not None], 1
        ),
        "mean_thickened_pct": ranking.mean(
            [
                float(day["thickened_solids_pct"])
                for day in days
                if day["thickened_solids_pct"] is not None
            ],
            2,
        ),
        "polymer_kg": polymer,
        "polymer_kg_per_tds": round(polymer / (feed_kg / 1000.0), 2) if feed_kg else None,
        "below_target_days": ranking.problem_days(days, "thickened_solids_below_target"),
        "supernatant_days": ranking.problem_days(days, "supernatant_tss_high"),
        "partial": not days,
    }


def thickener_trend(store: Store, thickener_code: str) -> dict[str, Any]:
    """Monthly capture and thickened solids."""
    unit = get_thickener(store, thickener_code)
    days = list_readings(store, str(unit["code"]))
    entries = [
        {
            "month": month,
            "days": len(rows),
            "mean_capture_pct": ranking.mean(
                [float(row["capture_pct"]) for row in rows if row["capture_pct"] is not None], 1
            ),
            "mean_thickened_pct": ranking.mean(
                [
                    float(row["thickened_solids_pct"])
                    for row in rows
                    if row["thickened_solids_pct"] is not None
                ],
                2,
            ),
            "feed_solids_kg": ranking.total(rows, "feed_solids_kg", 1),
        }
        for month, rows in ranking.monthly_groups(days)
    ]
    return {"thickener_code": unit["code"], "months": entries, "partial": not entries}
