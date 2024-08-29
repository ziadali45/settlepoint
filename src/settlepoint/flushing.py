"""Sewer flushing routes, their pipe segments and sediment risk.

A route is an ordered set of in-service pipe segments in one
catchment, flushed on a stated interval at a target cleansing
velocity. Sediment observations record depth against the pipe
diameter; the risk score combines how much of the bore is lost,
the observer's grade, a flat gradient that lets solids settle,
and a small bore that blocks sooner. Scheduling and flush
events live in ``flushing_programme``.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import entities, network, specs
from settlepoint.errors import conflict, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ROUTE_REGISTRY = entities.Registry("flush_routes", "flush route", "flush_route")
ROUTE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
CRITICALITY_WEIGHT = {"low": 0.8, "medium": 1.0, "high": 1.25, "critical": 1.5}
_ROUTE_SELECT = (
    "SELECT r.*, COUNT(s.code) AS segments,"
    " COALESCE(SUM(p.length_m), 0) AS total_length_m,"
    " MIN(p.diameter_mm) AS min_diameter_mm"
    " FROM flush_routes r"
    " LEFT JOIN flush_route_segments s ON s.route_code = r.code"
    " LEFT JOIN pipe_segments p ON p.code = s.pipe_code"
)


def pipe_volume_m3(diameter_mm: float, length_m: float) -> float:
    """Full-bore volume of one pipe segment, in cubic metres."""
    radius_m = diameter_mm / 2000.0
    return math.pi * radius_m * radius_m * length_m


def _dress_route(row: Row) -> Row:
    row["total_length_m"] = round(float(row["total_length_m"]), 2)
    return row


def create_route(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    name: str,
    interval_days: int,
    target_velocity_m_s: float,
    crew_size: int,
    *,
    criticality: str = "medium",
) -> Row:
    """Create an active flushing route in one catchment."""
    values = {
        "name": specs.require_text(name, "name"),
        "criticality": specs.require_choice(criticality, specs.CRITICALITIES, "criticality"),
        "interval_days": specs.require_int_between(interval_days, "interval_days", 1, 3650),
        "target_velocity_m_s": specs.require_positive_at_most(
            target_velocity_m_s, "target_velocity_m_s", 5.0
        ),
        "crew_size": specs.require_int_between(crew_size, "crew_size", 1, 20),
        "status": "active",
    }

    def check(catchment: Row) -> None:
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        ROUTE_REGISTRY,
        specs.require_code(code),
        network.get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_route,
        audit_prefix="catchment",
        check=check,
    )


def get_route(store: Store, code: str) -> Row:
    row = store.query_one(
        _ROUTE_SELECT + " WHERE r.code = ? GROUP BY r.code", (specs.require_code(code),)
    )
    if row is None:
        raise not_found("flush route", specs.require_code(code))
    return _dress_route(row)


def list_routes(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, specs.FLUSH_ROUTE_STATUSES, "status")
    rows = store.query_all(
        _ROUTE_SELECT + " WHERE (? IS NULL OR r.catchment_code = ?) AND (? IS NULL OR r.status = ?)"
        " GROUP BY r.code ORDER BY r.catchment_code, r.code",
        (catchment, catchment, wanted, wanted),
    )
    return [_dress_route(row) for row in rows]


def set_route_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    return entities.set_status(
        store,
        require_actor(actor),
        ROUTE_REGISTRY,
        ROUTE_TRANSITIONS,
        specs.FLUSH_ROUTE_STATUSES,
        get_route,
        code,
        status,
    )
