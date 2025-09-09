"""Disinfection byproduct monitoring: THM and HAA species results.

Chlorination credit lives in ``chlorination``; this module owns
what the chlorine leaves behind. Each result records the four
trihalomethane and five haloacetic-acid species in ug/L with the
dose, residual, TOC, temperature and pH that formed them, so
formation can be correlated with its drivers. Compliance is the
locational running annual average against the stated limits --
total THM 80 ug/L, HAA5 60 ug/L -- computed as the mean of the
four quarterly means, never a plain mean that a busy quarter
could dilute.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, ranking, specs
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
LOCATION_KINDS = ("effluent", "distribution", "storage", "process")
LOCATION_STATUSES = ("active", "suspended", "retired")
LOCATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
THM_SPECIES = (
    "chloroform_ug_l",
    "bromodichloromethane_ug_l",
    "dibromochloromethane_ug_l",
    "bromoform_ug_l",
)
HAA_SPECIES = (
    "monochloroacetic_ug_l",
    "dichloroacetic_ug_l",
    "trichloroacetic_ug_l",
    "monobromoacetic_ug_l",
    "dibromoacetic_ug_l",
)
TTHM_LIMIT_UG_L = 80.0
HAA5_LIMIT_UG_L = 60.0
WATCH_FRACTION = 0.8
LOCATION_REGISTRY = entities.Registry("dbp_locations", "DBP location", "dbp_location")


def result_verdict(row: Row) -> Row:
    tthm = round(sum(float(row[field]) for field in THM_SPECIES), 3)
    haa5 = round(sum(float(row[field]) for field in HAA_SPECIES), 3)
    problems = []
    if tthm > TTHM_LIMIT_UG_L:
        problems.append("tthm_above_limit")
    if haa5 > HAA5_LIMIT_UG_L:
        problems.append("haa5_above_limit")
    return {
        "tthm_ug_l": tthm,
        "haa5_ug_l": haa5,
        "tthm_limit_ug_l": TTHM_LIMIT_UG_L,
        "haa5_limit_ug_l": HAA5_LIMIT_UG_L,
        "tthm_headroom_pct": round(100.0 * (TTHM_LIMIT_UG_L - tthm) / TTHM_LIMIT_UG_L, 2),
        "haa5_headroom_pct": round(100.0 * (HAA5_LIMIT_UG_L - haa5) / HAA5_LIMIT_UG_L, 2),
        "brominated_thm_pct": ranking.pct(tthm - float(row["chloroform_ug_l"]), tthm, 2),
        **entities.verdict_fields(problems),
    }


def create_location(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    location_name: str,
    location_kind: str,
    location_interval_days: int,
) -> Row:
    """Register a DBP sampling location at one plant."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        LOCATION_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(location_name, "name"),
            "kind": specs.require_choice(location_kind, LOCATION_KINDS, "kind"),
            "interval_days": specs.require_whole(location_interval_days, "interval_days", 1, 365),
            "status": "active",
        },
        get_location,
    )


def get_location(store: Store, code: str) -> Row:
    location = store.fetch_code("dbp_locations", "DBP location", code)
    latest = store.query_one(
        "SELECT * FROM dbp_results WHERE location_code = ?"
        " ORDER BY sampled_on DESC, code DESC LIMIT 1",
        (location["code"],),
    )
    counts = store.query_one_required(
        "SELECT COUNT(*) AS results FROM dbp_results WHERE location_code = ?", (location["code"],)
    )
    return {
        **location,
        "results": int(counts["results"]),
        "latest_sampled_on": latest["sampled_on"] if latest else None,
        "latest_tthm_ug_l": result_verdict(latest)["tthm_ug_l"] if latest else None,
        "latest_haa5_ug_l": result_verdict(latest)["haa5_ug_l"] if latest else None,
    }


def list_locations(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    return ranking.list_plant_entities(
        store, "dbp_locations", LOCATION_STATUSES, get_location, plant_code, status
    )


set_location_status = entities.status_setter(
    LOCATION_REGISTRY, LOCATION_TRANSITIONS, LOCATION_STATUSES, get_location
)
