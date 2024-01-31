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
from settlepoint.errors import duplicate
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
