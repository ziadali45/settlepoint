"""Membrane and tertiary treatment: flux, TMP and fouling.

A membrane train is judged on temperature-corrected
permeability (flux per unit transmembrane pressure, corrected
to 20 C with the stated 1.03-per-degree viscosity factor), not
raw flux: cold water alone looks like fouling. The fouling
rate since the last clean projects when permeability reaches
the cleaning threshold, so cleans are planned instead of
discovered.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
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
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    area = specs.require_positive(membrane_area_m2, "membrane_area_m2")
    flux = specs.require_positive(design_flux_lmh, "design_flux_lmh")
    tmp = specs.require_positive(max_tmp_kpa, "max_tmp_kpa")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("membrane_trains", code):
            raise duplicate("membrane train", code)
        store.execute(
            "INSERT INTO membrane_trains (code, plant_code, name,"
            " membrane_area_m2, design_flux_lmh, max_tmp_kpa, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (code, plant["code"], name, area, flux, tmp, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "membrane_train", code, str(plant["code"]))
    return get_train(store, code)


def get_train(store: Store, code: str) -> dict[str, Any]:
    train = store.fetch_code("membrane_trains", "membrane train", code)
    latest = store.query_one(
        "SELECT * FROM membrane_readings WHERE train_code = ? ORDER BY read_on DESC LIMIT 1",
        (train["code"],),
    )
    return {
        **train,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_permeability": _verdict(train, latest)["permeability_lmh_per_kpa"]
        if latest
        else None,
    }


def list_trains(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "membrane_trains", "plant_code, code", plant_code, status, specs.MEMBRANE_TRAIN_STATUSES
    )
    return [get_train(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.MEMBRANE_TRAIN_STATUSES, "status")
    with store.transaction():
        train = store.fetch_code("membrane_trains", "membrane train", code)
        specs.require_transition("membrane train", TRANSITIONS, str(train["status"]), target)
        store.execute(
            "UPDATE membrane_trains SET status = ? WHERE code = ?", (target, train["code"])
        )
        store.audit(actor, "status", "membrane_train", str(train["code"]), target)
    return get_train(store, str(train["code"]))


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
        "problems": problems,
        "performing": not problems,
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
    with store.transaction():
        train = store.fetch_code("membrane_trains", "membrane train", train_code)
        if train["status"] == "out_of_service":
            raise conflict("an out-of-service train cannot record production")
        existing = store.query_one(
            "SELECT 1 AS x FROM membrane_readings WHERE train_code = ? AND read_on = ?",
            (train["code"], day),
        )
        if existing is not None:
            raise duplicate("membrane reading", f"{train['code']}/{day}")
        store.execute(
            "INSERT INTO membrane_readings (train_code, read_on, permeate_m3,"
            " feed_m3, tmp_kpa, temperature_c, run_hours, turbidity_ntu, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                train["code"],
                day,
                permeate,
                feed,
                tmp,
                temperature,
                hours,
                turbidity,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "membrane", str(train["code"]), day)
    row = {
        "train_code": train["code"],
        "read_on": day,
        "permeate_m3": permeate,
        "feed_m3": feed,
        "tmp_kpa": tmp,
        "temperature_c": temperature,
        "run_hours": hours,
        "turbidity_ntu": turbidity,
    }
    return {**row, **_verdict(train, row)}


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


def train_summary(
    store: Store, train_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Production, recovery, permeability and problem days."""
    train = get_train(store, train_code)
    days = list_readings(store, str(train["code"]), since, until)
    permeabilities = [
        float(day["permeability_lmh_per_kpa"])
        for day in days
        if day["permeability_lmh_per_kpa"] is not None
    ]
    return {
        "train_code": train["code"],
        "plant_code": train["plant_code"],
        "status": train["status"],
        "days": len(days),
        "permeate_m3": ranking.total(days, "permeate_m3", 1),
        "mean_flux_lmh": ranking.mean(ranking.field_values(days, "flux_lmh"), 2),
        "mean_permeability": ranking.mean(permeabilities, 4),
        "latest_permeability": permeabilities[0] if permeabilities else None,
        "mean_recovery_pct": ranking.mean(
            [float(day["recovery_pct"]) for day in days if day["recovery_pct"] is not None], 1
        ),
        "tmp_breach_days": ranking.problem_days(days, "tmp_above_limit"),
        "turbidity_days": ranking.problem_days(days, "permeate_turbidity_high"),
        "cleans": len(list_cleans(store, str(train["code"]))),
        "partial": not days,
    }


def fouling_forecast(store: Store, train_code: str, clean_threshold: float) -> dict[str, Any]:
    """Project when permeability reaches the cleaning threshold.

    Linear fit over readings since the last clean (or all
    readings when never cleaned); the method and window are
    named so the projection is not mistaken for a guarantee.
    """
    threshold = specs.require_positive(clean_threshold, "clean_threshold")
    train = get_train(store, train_code)
    cleans = list_cleans(store, str(train["code"]))
    since = str(cleans[0]["cleaned_on"]) if cleans else None
    days = list(reversed(list_readings(store, str(train["code"]), since)))
    points = [
        (specs.parse_date(str(day["read_on"]), "read_on"), float(day["permeability_lmh_per_kpa"]))
        for day in days
        if day["permeability_lmh_per_kpa"] is not None
    ]
    if len(points) < 2:
        return {
            "train_code": train["code"],
            "readings_used": len(points),
            "fouling_rate_per_day": None,
            "days_to_threshold": None,
            "partial": True,
        }
    first_day, first_value = points[0]
    last_day, last_value = points[-1]
    span = max((last_day - first_day).days, 1)
    rate = (last_value - first_value) / span
    days_to = None
    if rate < 0 and last_value > threshold:
        days_to = round((last_value - threshold) / abs(rate), 1)
    return {
        "train_code": train["code"],
        "since_last_clean": since,
        "readings_used": len(points),
        "current_permeability": round(last_value, 4),
        "clean_threshold": threshold,
        "fouling_rate_per_day": round(rate, 6),
        "days_to_threshold": days_to,
        "already_below_threshold": last_value <= threshold,
        "method": "linear permeability trend since last clean",
        "partial": False,
    }


def compare_trains(store: Store, plant_code: str) -> dict[str, Any]:
    """Rank a plant's trains by latest permeability."""
    plant = plants.get_plant(store, plant_code)
    summaries = [
        train_summary(store, str(train["code"])) for train in list_trains(store, str(plant["code"]))
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (
            summary["latest_permeability"] is None,
            -(summary["latest_permeability"] or 0.0),
            str(summary["train_code"]),
        ),
    )
    return {
        "plant_code": plant["code"],
        "trains": ranked,
        "best_permeability": ranked[0]["train_code"]
        if ranked and ranked[0]["latest_permeability"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def capacity_check(store: Store, plant_code: str, required_m3d: float) -> dict[str, Any]:
    """Design capacity of in-service trains against a requirement."""
    required = specs.require_non_negative(required_m3d, "required_m3d")
    plant = plants.get_plant(store, plant_code)
    trains = [
        train for train in list_trains(store, str(plant["code"])) if train["status"] == "in_service"
    ]
    capacity = sum(
        float(train["membrane_area_m2"]) * float(train["design_flux_lmh"]) * 24.0 / 1000.0
        for train in trains
    )
    return {
        "plant_code": plant["code"],
        "in_service_trains": len(trains),
        "design_capacity_m3d": round(capacity, 1),
        "required_m3d": required,
        "headroom_m3d": round(capacity - required, 1),
        "covers_requirement": capacity >= required,
        "partial": not trains,
    }
