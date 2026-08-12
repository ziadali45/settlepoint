"""Disinfection byproduct monitoring: THM and HAA species results.

Chlorination credit lives in ``chlorination``; this module owns
what the chlorine leaves behind. Each result records the four
trihalomethane and five haloacetic-acid species in ug/L with the
dose, residual, TOC, temperature and pH that formed them, so
formation can be correlated with its drivers. The locational
running annual average and that correlation live in
``dbp_reports``; the stated limits -- total THM 80 ug/L, HAA5
60 ug/L -- stay here with the results they judge.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, entity_shapes, queries, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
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
        **entity_readings.verdict_fields(problems),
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


_LATEST = (
    entity_shapes.LatestSpec("result", "dbp_results", "location_code", ("sampled_on", "code")),
)


def _dress_location(location: Row, latest: entity_shapes.Latest) -> Row:
    result = latest["result"]
    return {
        **location,
        "latest_sampled_on": result["sampled_on"] if result else None,
        "latest_tthm_ug_l": result_verdict(result)["tthm_ug_l"] if result else None,
        "latest_haa5_ug_l": result_verdict(result)["haa5_ug_l"] if result else None,
    }


def get_location(store: Store, code: str) -> Row:
    location = store.fetch_code("dbp_locations", "DBP location", code)
    counts = store.query_one_required(
        "SELECT COUNT(*) AS results FROM dbp_results WHERE location_code = ?", (location["code"],)
    )
    dressed = entity_shapes.dress_entity(store, location, _LATEST, _dress_location)
    return {**dressed, "results": int(counts["results"])}


def list_locations(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    locations = entity_shapes.list_plant_entities(
        store, "dbp_locations", LOCATION_STATUSES, _dress_location, _LATEST, plant_code, status
    )
    counts = {
        str(row["location_code"]): int(row["results"])
        for row in store.query_all(
            "SELECT location_code, COUNT(*) AS results FROM dbp_results GROUP BY location_code"
        )
    }
    return [{**location, "results": counts.get(str(location["code"]), 0)} for location in locations]


set_location_status = entities.status_setter(
    LOCATION_REGISTRY, LOCATION_TRANSITIONS, LOCATION_STATUSES, get_location
)


_RESULT_SELECT = (
    "SELECT r.*, l.plant_code, l.kind AS location_kind FROM dbp_results r"
    " JOIN dbp_locations l ON l.code = r.location_code"
)


def list_results(
    store: Store,
    location_code: str | None = None,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    location = specs.optional_code(location_code, "location")
    plant = specs.optional_code(plant_code, "plant")
    return queries.dated_rows(
        store,
        _RESULT_SELECT
        + " WHERE (? IS NULL OR r.location_code = ?) AND (? IS NULL OR l.plant_code = ?)"
        " AND (? IS NULL OR r.sampled_on >= ?) AND (? IS NULL OR r.sampled_on <= ?)"
        " ORDER BY r.sampled_on, r.location_code, r.code",
        [location, plant],
        since,
        until,
        result_verdict,
    )


def record_result(
    store: Store,
    actor: str | None,
    code: str,
    location_code: str,
    sampled_on: str,
    result_dose_mg_l: float,
    result_residual_mg_l: float,
    result_toc_mg_l: float,
    *,
    result_temperature_c: float = 20.0,
    result_ph: float = 7.5,
    **species: float,
) -> Row:
    """Record one THM/HAA species result with its formation drivers."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(sampled_on, "sampled_on").isoformat()
    expected = set(THM_SPECIES) | set(HAA_SPECIES)
    if set(species) != expected:
        missing = sorted(expected - set(species))
        unknown = sorted(set(species) - expected)
        raise invalid("species", f"missing {missing}, unknown {unknown}")
    values: dict[str, Any] = {
        field: specs.require_non_negative(species[field], field)
        for field in (*THM_SPECIES, *HAA_SPECIES)
    }
    dose = specs.require_non_negative(result_dose_mg_l, "dose_mg_l")
    residual = specs.require_non_negative(result_residual_mg_l, "residual_mg_l")
    if residual > dose:
        raise invalid("residual_mg_l", "free residual cannot exceed the applied dose")
    temperature = specs.require_non_negative(result_temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    ph = specs.require_non_negative(result_ph, "ph")
    if ph > 14.0:
        raise invalid("ph", "must be between 0 and 14")
    values.update(
        {
            "dose_mg_l": dose,
            "residual_mg_l": residual,
            "toc_mg_l": specs.require_non_negative(result_toc_mg_l, "toc_mg_l"),
            "temperature_c": temperature,
            "ph": ph,
        }
    )
    with store.transaction():
        location = get_location(store, location_code)
        if location["status"] == "retired":
            raise conflict(f"DBP location {location['code']} is retired")
        if store.exists("dbp_results", code):
            raise duplicate("DBP result", code)
        clash = store.query_one(
            "SELECT code FROM dbp_results WHERE location_code = ? AND sampled_on = ?",
            (location["code"], day),
        )
        if clash is not None:
            raise conflict(f"location already has a result on {day} ({clash['code']})")
        store.insert_row(
            "dbp_results",
            {
                "code": code,
                "location_code": location["code"],
                "sampled_on": day,
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "record", "dbp_location", str(location["code"]), day)
    return next(r for r in list_results(store, str(location["code"])) if r["code"] == code)
