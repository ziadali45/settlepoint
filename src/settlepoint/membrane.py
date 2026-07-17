"""Membrane and tertiary treatment: flux, TMP and fouling.

A membrane train is judged on temperature-corrected
permeability (flux per unit transmembrane pressure, corrected
to 20 C with the stated 1.03-per-degree viscosity factor), not
raw flux: cold water alone looks like fouling. The fouling
rate since the last clean projects when permeability reaches
the cleaning threshold, so cleans are planned instead of
discovered. Reporting lives in ``membrane_reports``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, entity_shapes, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

TEMP_CORRECTION_PER_C = 1.03
CLEAN_KINDS = ("maintenance", "recovery", "integrity_repair")
TURBIDITY_LIMIT_NTU = 0.3
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "cleaning", "out_of_service"),
    "standby": ("in_service", "cleaning", "out_of_service"),
    "cleaning": ("in_service", "standby", "out_of_service"),
    "out_of_service": ("standby", "cleaning"),
}
_READING = entity_readings.ReadingShape(
    entities.Registry("membrane_trains", "membrane train", "membrane"),
    "membrane_readings",
    "train_code",
    "membrane reading",
    "an out-of-service train cannot record production",
)


def create_train(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    membrane_area_m2: float,
    design_flux_lmh: float,
    max_tmp_kpa: float,
) -> dict[str, Any]:
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        entities.Registry("membrane_trains", "membrane train", "membrane_train"),
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "membrane_area_m2": specs.require_positive(membrane_area_m2, "membrane_area_m2"),
            "design_flux_lmh": specs.require_positive(design_flux_lmh, "design_flux_lmh"),
            "max_tmp_kpa": specs.require_positive(max_tmp_kpa, "max_tmp_kpa"),
            "status": "in_service",
        },
        get_train,
    )


_LATEST = (entity_shapes.LatestSpec("reading", "membrane_readings", "train_code", ("read_on",)),)


def _dress_train(train: dict[str, Any], latest: entity_shapes.Latest) -> dict[str, Any]:
    return entity_shapes.dress_latest_reading(
        train,
        latest,
        "latest_permeability",
        lambda row, reading: _verdict(row, reading)["permeability_lmh_per_kpa"],
    )


def get_train(store: Store, code: str) -> dict[str, Any]:
    train = store.fetch_code("membrane_trains", "membrane train", code)
    return entity_shapes.dress_entity(store, train, _LATEST, _dress_train)


def list_trains(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return entity_shapes.list_plant_entities(
        store,
        "membrane_trains",
        specs.MEMBRANE_TRAIN_STATUSES,
        _dress_train,
        _LATEST,
        plant_code,
        status,
    )


set_status = entities.status_setter(
    entities.Registry("membrane_trains", "membrane train", "membrane_train"),
    TRANSITIONS,
    specs.MEMBRANE_TRAIN_STATUSES,
    get_train,
)


def _verdict(train: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    area = float(train["membrane_area_m2"])
    hours = float(row["run_hours"])
    flux = float(row["permeate_m3"]) * 1000.0 / (area * hours) if hours else 0.0
    tmp = float(row["tmp_kpa"])
    corrected_flux = flux * TEMP_CORRECTION_PER_C ** (20.0 - float(row["temperature_c"]))
    permeability = corrected_flux / tmp if tmp else None
    feed = float(row["feed_m3"])
    problems: list[str] = []
    if tmp > float(train["max_tmp_kpa"]):
        problems.append("tmp_above_limit")
    if flux > float(train["design_flux_lmh"]) * 1.1:
        problems.append("flux_above_design")
    turbidity = row["turbidity_ntu"]
    if turbidity is not None and float(turbidity) > TURBIDITY_LIMIT_NTU:
        problems.append("permeate_turbidity_high")
    return {
        "flux_lmh": round(flux, 2),
        "corrected_flux_lmh": round(corrected_flux, 2),
        "permeability_lmh_per_kpa": round(permeability, 4) if permeability is not None else None,
        "recovery_pct": ranking.pct(float(row["permeate_m3"]), feed),
        **entity_readings.verdict_fields(problems, "performing"),
    }


def record_reading(
    store: Store,
    actor: str | None,
    train_code: str,
    read_on: str,
    permeate_m3: float,
    feed_m3: float,
    tmp_kpa: float,
    *,
    temperature_c: float = 20.0,
    run_hours: float = 24.0,
    turbidity_ntu: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    permeate = specs.require_non_negative(permeate_m3, "permeate_m3")
    feed = specs.require_non_negative(feed_m3, "feed_m3")
    if permeate > feed:
        raise invalid("permeate_m3", "permeate cannot exceed feed")
    tmp = specs.require_non_negative(tmp_kpa, "tmp_kpa")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    hours = specs.require_positive(run_hours, "run_hours")
    if hours > 24.0:
        raise invalid("run_hours", "a day has at most 24 run hours")
    turbidity = (
        None
        if turbidity_ntu is None
        else specs.require_non_negative(turbidity_ntu, "turbidity_ntu")
    )
    return entity_readings.record_shaped_reading(
        store,
        actor,
        _READING,
        train_code,
        day,
        {
            "permeate_m3": permeate,
            "feed_m3": feed,
            "tmp_kpa": tmp,
            "temperature_c": temperature,
            "run_hours": hours,
            "turbidity_ntu": turbidity,
        },
        {},
        _verdict,
    )


def list_readings(
    store: Store, train_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    train = store.fetch_code("membrane_trains", "membrane train", train_code)
    rows = store.query_all(
        "SELECT * FROM membrane_readings WHERE train_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (train["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(train, row)} for row in rows]


def record_clean(
    store: Store,
    actor: str | None,
    code: str,
    train_code: str,
    cleaned_on: str,
    clean_kind: str,
    *,
    chemical: str = "",
    permeability_before: float | None = None,
    permeability_after: float | None = None,
    downtime_hours: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(cleaned_on, "cleaned_on").isoformat()
    kind = specs.require_choice(clean_kind, CLEAN_KINDS, "clean_kind")
    downtime = specs.require_non_negative(downtime_hours, "downtime_hours")
    before = (
        None
        if permeability_before is None
        else specs.require_non_negative(permeability_before, "permeability_before")
    )
    after = (
        None
        if permeability_after is None
        else specs.require_non_negative(permeability_after, "permeability_after")
    )
    with store.transaction():
        train = store.fetch_code("membrane_trains", "membrane train", train_code)
        if store.exists("membrane_cleans", code):
            raise duplicate("membrane clean", code)
        store.execute(
            "INSERT INTO membrane_cleans (code, train_code, cleaned_on, clean_kind,"
            " chemical, permeability_before, permeability_after, downtime_hours,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                train["code"],
                day,
                kind,
                chemical.strip(),
                before,
                after,
                downtime,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "clean", "membrane_train", str(train["code"]), kind)
    row = store.fetch_code("membrane_cleans", "membrane clean", code)
    recovery = (
        ranking.pct(after - before, before) if before is not None and after is not None else None
    )
    return {**row, "permeability_recovery_pct": recovery}


def list_cleans(store: Store, train_code: str | None = None) -> list[dict[str, Any]]:
    train = specs.optional_code(train_code, "train")
    return store.query_all(
        "SELECT * FROM membrane_cleans WHERE (? IS NULL OR train_code = ?)"
        " ORDER BY cleaned_on DESC, code",
        (train, train),
    )
