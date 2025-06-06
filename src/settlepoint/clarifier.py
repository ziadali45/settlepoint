"""Secondary clarifier loading and blanket control.

Clarifiers fail by hydraulics or by solids flux, and the two
need different responses: surface overflow rate against flow,
solids loading rate against flow plus RAS at MLSS. Both are
computed daily with blanket depth, so a rising blanket at
normal loading points at settling, not at the pumps.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_shapes, ranking, specs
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
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        entities.Registry("clarifiers", "clarifier", "clarifier"),
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "surface_area_m2": specs.require_positive(surface_area_m2, "surface_area_m2"),
            "depth_m": specs.optional_positive(depth_m, "depth_m"),
            "max_sor_m_h": specs.require_positive(max_sor_m_h, "max_sor_m_h"),
            "max_solids_loading_kg_m2_h": specs.require_positive(
                max_solids_loading_kg_m2_h, "max_solids_loading_kg_m2_h"
            ),
            "status": "in_service",
        },
        get_clarifier,
    )


_LATEST = (
    entity_shapes.LatestSpec("reading", "clarifier_readings", "clarifier_code", ("read_on",)),
)


def _dress_clarifier(clarifier: dict[str, Any], latest: entity_shapes.Latest) -> dict[str, Any]:
    reading = latest["reading"]
    return {
        **clarifier,
        "latest_read_on": reading["read_on"] if reading else None,
        "latest_sor_m_h": _verdict(clarifier, reading)["sor_m_h"] if reading else None,
    }


def get_clarifier(store: Store, code: str) -> dict[str, Any]:
    clarifier = store.fetch_code("clarifiers", "clarifier", code)
    return entity_shapes.dress_entity(store, clarifier, _LATEST, _dress_clarifier)


def list_clarifiers(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return entity_shapes.list_plant_entities(
        store, "clarifiers", CLARIFIER_STATUSES, _dress_clarifier, _LATEST, plant_code, status
    )


set_status = entities.status_setter(
    entities.Registry("clarifiers", "clarifier", "clarifier"),
    TRANSITIONS,
    CLARIFIER_STATUSES,
    get_clarifier,
)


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
        **entities.verdict_fields(problems, "performing"),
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
    values.update(
        specs.optional_non_negative(
            {
                "blanket_depth_m": blanket_depth_m,
                "effluent_tss_mg_l": effluent_tss_mg_l,
                "scraper_run_hours": scraper_run_hours,
            }
        )
    )
    return entities.record_reading(
        store,
        actor,
        entities.Registry("clarifiers", "clarifier", "clarifier"),
        "clarifier_readings",
        "clarifier_code",
        clarifier_code,
        day,
        values,
        _verdict,
        reading_label="clarifier reading",
        refused_message="an out-of-service clarifier cannot record flow",
    )


def list_readings(
    store: Store, clarifier_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    return entity_shapes.list_entity_readings(
        store,
        "clarifiers",
        "clarifier",
        "clarifier_readings",
        "clarifier_code",
        _verdict,
        clarifier_code,
        since,
        until,
    )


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
        "mean_blanket_depth_m": ranking.optional_mean(days, "blanket_depth_m", 2),
        "sor_breach_days": ranking.problem_days(days, "surface_overflow_rate_high"),
        "blanket_days": ranking.problem_days(days, "blanket_too_deep"),
        "partial": not days,
    }


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Hydraulic capacity of in-service clarifiers at peak flow."""
    return entity_shapes.hydraulic_capacity(
        store,
        plant_code,
        peak_flow_m3d,
        list_clarifiers,
        "surface_area_m2",
        "max_sor_m_h",
        "in_service_clarifiers",
    )
