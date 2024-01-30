"""Secondary clarifier loading and blanket control.

Clarifiers fail by hydraulics or by solids flux, and the two
need different responses: surface overflow rate against flow,
solids loading rate against flow plus RAS at MLSS. Both are
computed daily with blanket depth, so a rising blanket at
normal loading points at settling, not at the pumps.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

CLARIFIER_STATUSES = ("in_service", "standby", "out_of_service")
EFFLUENT_TSS_LIMIT_MG_L = 35.0
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "out_of_service"),
    "standby": ("in_service", "out_of_service"),
    "out_of_service": ("standby",),
}


def create_clarifier(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    surface_area_m2: float,
    *,
    depth_m: float | None = None,
    max_sor_m_h: float = 1.5,
    max_solids_loading_kg_m2_h: float = 6.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    area = specs.require_positive(surface_area_m2, "surface_area_m2")
    depth = None if depth_m is None else specs.require_positive(depth_m, "depth_m")
    sor = specs.require_positive(max_sor_m_h, "max_sor_m_h")
    loading = specs.require_positive(max_solids_loading_kg_m2_h, "max_solids_loading_kg_m2_h")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("clarifiers", code):
            raise duplicate("clarifier", code)
        store.execute(
            "INSERT INTO clarifiers (code, plant_code, name, surface_area_m2,"
            " depth_m, max_sor_m_h, max_solids_loading_kg_m2_h, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                area,
                depth,
                sor,
                loading,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "clarifier", code, str(plant["code"]))
    return get_clarifier(store, code)


def get_clarifier(store: Store, code: str) -> dict[str, Any]:
    clarifier = store.fetch_code("clarifiers", "clarifier", code)
    latest = store.query_one(
        "SELECT * FROM clarifier_readings WHERE clarifier_code = ? ORDER BY read_on DESC LIMIT 1",
        (clarifier["code"],),
    )
    return {
        **clarifier,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_sor_m_h": _verdict(clarifier, latest)["sor_m_h"] if latest else None,
    }


def list_clarifiers(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "clarifiers", "plant_code, code", plant_code, status, CLARIFIER_STATUSES
    )
    return [get_clarifier(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, CLARIFIER_STATUSES, "status")
    with store.transaction():
        clarifier = store.fetch_code("clarifiers", "clarifier", code)
        specs.require_transition("clarifier", TRANSITIONS, str(clarifier["status"]), target)
        store.execute(
            "UPDATE clarifiers SET status = ? WHERE code = ?", (target, clarifier["code"])
        )
        store.audit(actor, "status", "clarifier", str(clarifier["code"]), target)
    return get_clarifier(store, str(clarifier["code"]))


def _verdict(clarifier: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    area = float(clarifier["surface_area_m2"])
    flow_h = float(row["flow_m3d"]) / 24.0
    sor = flow_h / area
    solids_flux = (flow_h + float(row["ras_flow_m3d"]) / 24.0) * float(row["mlss_mg_l"]) / 1000.0
    loading = solids_flux / area
    problems: list[str] = []
    if sor > float(clarifier["max_sor_m_h"]):
        problems.append("surface_overflow_rate_high")
    if loading > float(clarifier["max_solids_loading_kg_m2_h"]):
        problems.append("solids_loading_high")
    depth = clarifier["depth_m"]
    blanket = row["blanket_depth_m"]
    if depth is not None and blanket is not None and float(blanket) > 0.5 * float(depth):
        problems.append("blanket_too_deep")
    tss = row["effluent_tss_mg_l"]
    if tss is not None and float(tss) > EFFLUENT_TSS_LIMIT_MG_L:
        problems.append("effluent_tss_high")
    return {
        "sor_m_h": round(sor, 3),
        "solids_loading_kg_m2_h": round(loading, 3),
        "ras_ratio_pct": ranking.pct(float(row["ras_flow_m3d"]), float(row["flow_m3d"])),
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    clarifier_code: str,
    read_on: str,
    flow_m3d: float,
    mlss_mg_l: float,
    *,
    ras_flow_m3d: float = 0.0,
    blanket_depth_m: float | None = None,
    effluent_tss_mg_l: float | None = None,
    scraper_run_hours: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "flow_m3d": specs.require_non_negative(flow_m3d, "flow_m3d"),
        "ras_flow_m3d": specs.require_non_negative(ras_flow_m3d, "ras_flow_m3d"),
        "mlss_mg_l": specs.require_non_negative(mlss_mg_l, "mlss_mg_l"),
    }
    optional = {
        "blanket_depth_m": blanket_depth_m,
        "effluent_tss_mg_l": effluent_tss_mg_l,
        "scraper_run_hours": scraper_run_hours,
    }
    for name, value in optional.items():
        values[name] = None if value is None else specs.require_non_negative(value, name)
    with store.transaction():
        clarifier = store.fetch_code("clarifiers", "clarifier", clarifier_code)
        if clarifier["status"] == "out_of_service":
            raise conflict("an out-of-service clarifier cannot record flow")
        existing = store.query_one(
            "SELECT 1 AS x FROM clarifier_readings WHERE clarifier_code = ? AND read_on = ?",
            (clarifier["code"], day),
        )
        if existing is not None:
            raise duplicate("clarifier reading", f"{clarifier['code']}/{day}")
        store.execute(
            "INSERT INTO clarifier_readings (clarifier_code, read_on, flow_m3d,"
            " ras_flow_m3d, mlss_mg_l, blanket_depth_m, effluent_tss_mg_l,"
            " scraper_run_hours, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clarifier["code"],
                day,
                values["flow_m3d"],
                values["ras_flow_m3d"],
                values["mlss_mg_l"],
                values["blanket_depth_m"],
                values["effluent_tss_mg_l"],
                values["scraper_run_hours"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "clarifier", str(clarifier["code"]), day)
    row = {"clarifier_code": clarifier["code"], "read_on": day, **values}
    return {**row, **_verdict(clarifier, row)}


def list_readings(
    store: Store, clarifier_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    clarifier = store.fetch_code("clarifiers", "clarifier", clarifier_code)
    rows = store.query_all(
        "SELECT * FROM clarifier_readings WHERE clarifier_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (clarifier["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(clarifier, row)} for row in rows]


def clarifier_summary(
    store: Store, clarifier_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Loading averages, peak SOR and problem days."""
    clarifier = get_clarifier(store, clarifier_code)
    days = list_readings(store, str(clarifier["code"]), since, until)
    sors = ranking.field_values(days, "sor_m_h")
    return {
        "clarifier_code": clarifier["code"],
        "plant_code": clarifier["plant_code"],
        "status": clarifier["status"],
        "days": len(days),
        "mean_sor_m_h": ranking.mean(sors, 3),
        "peak_sor_m_h": round(max(sors), 3) if sors else None,
        "mean_solids_loading_kg_m2_h": ranking.mean(
            ranking.field_values(days, "solids_loading_kg_m2_h"), 3
        ),
        "mean_blanket_depth_m": ranking.mean(
            [float(day["blanket_depth_m"]) for day in days if day["blanket_depth_m"] is not None], 2
        ),
        "sor_breach_days": ranking.problem_days(days, "surface_overflow_rate_high"),
        "blanket_days": ranking.problem_days(days, "blanket_too_deep"),
        "partial": not days,
    }


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Hydraulic capacity of in-service clarifiers at peak flow."""
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    clarifiers = [
        item
        for item in list_clarifiers(store, str(plant["code"]))
        if item["status"] == "in_service"
    ]
    capacity = sum(
        float(item["surface_area_m2"]) * float(item["max_sor_m_h"]) * 24.0 for item in clarifiers
    )
    return {
        "plant_code": plant["code"],
        "in_service_clarifiers": len(clarifiers),
        "hydraulic_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "covers_peak": capacity >= peak,
        "partial": not clarifiers,
    }
