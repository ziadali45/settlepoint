"""Tertiary filtration performance and backwash control.

A tertiary filter earns its place by polishing clarifier
effluent to a low solids target without spending its life in
backwash. Filtration rate, headloss growth, solids removal and
backwash water share are therefore tracked together: good
effluent bought with excessive washwater is not good operation.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

FILTER_KINDS = ("sand", "cloth", "disc", "membrane_bioreactor_polish")
FILTER_STATUSES = ("in_service", "standby", "out_of_service")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "out_of_service"),
    "standby": ("in_service", "out_of_service"),
    "out_of_service": ("standby",),
}
MAX_BACKWASH_WATER_PCT = 5.0


def create_filter(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    media_area_m2: float,
    *,
    kind: str = "sand",
    max_filtration_rate_m_h: float = 10.0,
    max_headloss_m: float = 2.5,
    target_tss_mg_l: float = 10.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, FILTER_KINDS, "kind")
    area = specs.require_positive(media_area_m2, "media_area_m2")
    rate = specs.require_positive(max_filtration_rate_m_h, "max_filtration_rate_m_h")
    headloss = specs.require_positive(max_headloss_m, "max_headloss_m")
    target = specs.require_positive(target_tss_mg_l, "target_tss_mg_l")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("tertiary_filters", code):
            raise duplicate("tertiary filter", code)
        store.execute(
            "INSERT INTO tertiary_filters (code, plant_code, name, kind,"
            " media_area_m2, max_filtration_rate_m_h, max_headloss_m,"
            " target_tss_mg_l, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                area,
                rate,
                headloss,
                target,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "tertiary_filter", code, str(plant["code"]))
    return get_filter(store, code)


def get_filter(store: Store, code: str) -> dict[str, Any]:
    unit = store.fetch_code("tertiary_filters", "tertiary filter", code)
    latest = store.query_one(
        "SELECT * FROM tertiary_filter_readings WHERE filter_code = ?"
        " ORDER BY read_on DESC LIMIT 1",
        (unit["code"],),
    )
    backwash = store.query_one(
        "SELECT washed_at FROM tertiary_filter_backwashes WHERE filter_code = ?"
        " ORDER BY washed_at DESC LIMIT 1",
        (unit["code"],),
    )
    return {
        **unit,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_filtration_rate_m_h": (
            _verdict(unit, latest)["filtration_rate_m_h"] if latest else None
        ),
        "latest_backwash_at": backwash["washed_at"] if backwash else None,
    }


def list_filters(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "tertiary_filters", "plant_code, code", plant_code, status, FILTER_STATUSES
    )
    return [get_filter(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, FILTER_STATUSES, "status")
    with store.transaction():
        unit = store.fetch_code("tertiary_filters", "tertiary filter", code)
        specs.require_transition("tertiary filter", TRANSITIONS, str(unit["status"]), target)
        store.execute(
            "UPDATE tertiary_filters SET status = ? WHERE code = ?", (target, unit["code"])
        )
        store.audit(actor, "status", "tertiary_filter", str(unit["code"]), target)
    return get_filter(store, str(unit["code"]))


def _verdict(unit: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    rate = float(row["flow_m3d"]) / 24.0 / float(unit["media_area_m2"])
    influent = row["influent_tss_mg_l"]
    effluent = row["effluent_tss_mg_l"]
    removal = None
    if influent is not None and effluent is not None and float(influent) > 0:
        removal = ranking.pct(float(influent) - float(effluent), float(influent))
    problems: list[str] = []
    if rate > float(unit["max_filtration_rate_m_h"]):
        problems.append("filtration_rate_high")
    headloss = row["headloss_m"]
    if headloss is not None and float(headloss) > float(unit["max_headloss_m"]):
        problems.append("headloss_high_backwash_due")
    if effluent is not None and float(effluent) > float(unit["target_tss_mg_l"]):
        problems.append("effluent_tss_above_target")
    if removal is not None and removal < 0:
        problems.append("solids_passing_through")
    return {
        "filtration_rate_m_h": round(rate, 3),
        "tss_removal_pct": removal,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    filter_code: str,
    read_on: str,
    flow_m3d: float,
    *,
    influent_tss_mg_l: float | None = None,
    effluent_tss_mg_l: float | None = None,
    headloss_m: float | None = None,
    turbidity_ntu: float | None = None,
    run_hours: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {"flow_m3d": specs.require_non_negative(flow_m3d, "flow_m3d")}
    optional = {
        "influent_tss_mg_l": influent_tss_mg_l,
        "effluent_tss_mg_l": effluent_tss_mg_l,
        "headloss_m": headloss_m,
        "turbidity_ntu": turbidity_ntu,
        "run_hours": run_hours,
    }
    for name, value in optional.items():
        values[name] = None if value is None else specs.require_non_negative(value, name)
    with store.transaction():
        unit = store.fetch_code("tertiary_filters", "tertiary filter", filter_code)
        if unit["status"] == "out_of_service":
            raise conflict("an out-of-service filter cannot record flow")
        existing = store.query_one(
            "SELECT 1 AS x FROM tertiary_filter_readings WHERE filter_code = ? AND read_on = ?",
            (unit["code"], day),
        )
        if existing is not None:
            raise duplicate("filter reading", f"{unit['code']}/{day}")
        store.execute(
            "INSERT INTO tertiary_filter_readings (filter_code, read_on, flow_m3d,"
            " influent_tss_mg_l, effluent_tss_mg_l, headloss_m, turbidity_ntu,"
            " run_hours, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                unit["code"],
                day,
                values["flow_m3d"],
                values["influent_tss_mg_l"],
                values["effluent_tss_mg_l"],
                values["headloss_m"],
                values["turbidity_ntu"],
                values["run_hours"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "tertiary_filter", str(unit["code"]), day)
    row = {"filter_code": unit["code"], "read_on": day, **values}
    return {**row, **_verdict(unit, row)}


def list_readings(
    store: Store, filter_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    unit = store.fetch_code("tertiary_filters", "tertiary filter", filter_code)
    rows = store.query_all(
        "SELECT * FROM tertiary_filter_readings WHERE filter_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (unit["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(unit, row)} for row in rows]


def record_backwash(
    store: Store,
    actor: str | None,
    code: str,
    filter_code: str,
    washed_at: str,
    duration_min: float,
    water_used_m3: float,
    *,
    headloss_before_m: float | None = None,
    headloss_after_m: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    when = specs.format_datetime(specs.parse_datetime(washed_at, "washed_at"))
    duration = specs.require_positive(duration_min, "duration_min")
    water = specs.require_non_negative(water_used_m3, "water_used_m3")
    before = (
        None
        if headloss_before_m is None
        else specs.require_non_negative(headloss_before_m, "headloss_before_m")
    )
    after = (
        None
        if headloss_after_m is None
        else specs.require_non_negative(headloss_after_m, "headloss_after_m")
    )
    if before is not None and after is not None and after > before:
        raise invalid("headloss_after_m", "backwash cannot raise headloss")
    with store.transaction():
        unit = store.fetch_code("tertiary_filters", "tertiary filter", filter_code)
        if store.exists("tertiary_filter_backwashes", code):
            raise duplicate("backwash", code)
        store.execute(
            "INSERT INTO tertiary_filter_backwashes (code, filter_code, washed_at,"
            " duration_min, water_used_m3, headloss_before_m, headloss_after_m,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                unit["code"],
                when,
                duration,
                water,
                before,
                after,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "backwash", "tertiary_filter", str(unit["code"]), code)
    recovery = (
        ranking.pct(before - after, before)
        if before is not None and after is not None and before > 0
        else None
    )
    return {
        "code": code,
        "filter_code": unit["code"],
        "washed_at": when,
        "duration_min": duration,
        "water_used_m3": water,
        "headloss_before_m": before,
        "headloss_after_m": after,
        "headloss_recovery_pct": recovery,
    }


def list_backwashes(store: Store, filter_code: str) -> list[dict[str, Any]]:
    unit = store.fetch_code("tertiary_filters", "tertiary filter", filter_code)
    return store.query_all(
        "SELECT * FROM tertiary_filter_backwashes WHERE filter_code = ? ORDER BY washed_at DESC",
        (unit["code"],),
    )


def filter_summary(
    store: Store, filter_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Removal, rate, headloss and backwash-water share."""
    unit = get_filter(store, filter_code)
    days = list_readings(store, str(unit["code"]), since, until)
    washes = [
        wash
        for wash in list_backwashes(store, str(unit["code"]))
        if (since is None or str(wash["washed_at"])[:10] >= since)
        and (until is None or str(wash["washed_at"])[:10] <= until)
    ]
    treated = ranking.total(days, "flow_m3d", 1)
    wash_water = ranking.total(washes, "water_used_m3", 1)
    wash_pct = ranking.pct(wash_water, treated)
    removals = [float(day["tss_removal_pct"]) for day in days if day["tss_removal_pct"] is not None]
    return {
        "filter_code": unit["code"],
        "plant_code": unit["plant_code"],
        "status": unit["status"],
        "days": len(days),
        "mean_filtration_rate_m_h": ranking.mean(
            ranking.field_values(days, "filtration_rate_m_h"), 3
        ),
        "mean_tss_removal_pct": ranking.mean(removals, 1),
        "mean_effluent_tss_mg_l": ranking.mean(
            [
                float(day["effluent_tss_mg_l"])
                for day in days
                if day["effluent_tss_mg_l"] is not None
            ],
            1,
        ),
        "treated_m3": treated,
        "backwashes": len(washes),
        "backwash_water_m3": wash_water,
        "backwash_water_pct": wash_pct,
        "backwash_water_high": wash_pct is not None and wash_pct > MAX_BACKWASH_WATER_PCT,
        "headloss_days": ranking.problem_days(days, "headloss_high_backwash_due"),
        "target_breach_days": ranking.problem_days(days, "effluent_tss_above_target"),
        "partial": not days,
    }


def filter_trend(store: Store, filter_code: str) -> dict[str, Any]:
    """Monthly removal and effluent quality."""
    unit = get_filter(store, filter_code)
    days = list_readings(store, str(unit["code"]))
    entries = [
        {
            "month": month,
            "days": len(rows),
            "mean_tss_removal_pct": ranking.mean(
                [
                    float(row["tss_removal_pct"])
                    for row in rows
                    if row["tss_removal_pct"] is not None
                ],
                1,
            ),
            "mean_effluent_tss_mg_l": ranking.mean(
                [
                    float(row["effluent_tss_mg_l"])
                    for row in rows
                    if row["effluent_tss_mg_l"] is not None
                ],
                1,
            ),
            "treated_m3": ranking.total(rows, "flow_m3d", 1),
        }
        for month, rows in ranking.monthly_groups(days)
    ]
    return {"filter_code": unit["code"], "months": entries, "partial": not entries}


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Hydraulic capacity of in-service filters at peak flow."""
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    units = [
        item for item in list_filters(store, str(plant["code"])) if item["status"] == "in_service"
    ]
    capacity = sum(
        float(item["media_area_m2"]) * float(item["max_filtration_rate_m_h"]) * 24.0
        for item in units
    )
    return {
        "plant_code": plant["code"],
        "in_service_filters": len(units),
        "hydraulic_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "covers_peak": capacity >= peak,
        "partial": not units,
    }
