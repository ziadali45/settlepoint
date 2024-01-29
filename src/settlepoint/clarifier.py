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
from settlepoint.errors import duplicate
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
