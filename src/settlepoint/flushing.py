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

from settlepoint import entities, network, network_assets, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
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


_SEGMENT_SELECT = (
    "SELECT s.*, p.catchment_code, p.diameter_mm, p.length_m, p.material,"
    " p.status AS pipe_status, p.upstream_manhole_code, p.downstream_manhole_code,"
    " up.invert_level_m AS upstream_invert_m, down.invert_level_m AS downstream_invert_m"
    " FROM flush_route_segments s JOIN pipe_segments p ON p.code = s.pipe_code"
    " JOIN manholes up ON up.code = p.upstream_manhole_code"
    " JOIN manholes down ON down.code = p.downstream_manhole_code"
)


def _dress_segment(row: Row) -> Row:
    fall = float(row["upstream_invert_m"]) - float(row["downstream_invert_m"])
    row["gradient_pct"] = round(100.0 * fall / float(row["length_m"]), 3)
    row["flat"] = row["gradient_pct"] < network_assets.MIN_GRADIENT_PCT
    row["volume_m3"] = round(pipe_volume_m3(float(row["diameter_mm"]), float(row["length_m"])), 3)
    return row


def route_segments(store: Store, route_code: str) -> list[Row]:
    """Ordered segments of one route, gradient and volume derived."""
    route = get_route(store, route_code)
    rows = store.query_all(
        _SEGMENT_SELECT + " WHERE s.route_code = ? ORDER BY s.sequence_no", (route["code"],)
    )
    return [_dress_segment(row) for row in rows]


def add_segment(
    store: Store, actor: str | None, code: str, route_code: str, pipe_code: str, sequence_no: int
) -> Row:
    """Add one in-service pipe of the route's catchment at a sequence."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    sequence = specs.require_positive_int(sequence_no, "sequence_no")
    with store.transaction():
        route = get_route(store, route_code)
        if route["status"] == "retired":
            raise conflict(f"flush route {route['code']} is retired")
        pipe = network_assets.get_pipe(store, pipe_code)
        if pipe["catchment_code"] != route["catchment_code"]:
            raise conflict("pipe belongs to a different catchment than the route")
        if pipe["status"] != "in_service":
            raise invalid("pipe", f"{pipe['code']} is {pipe['status']}, not in_service")
        if store.exists("flush_route_segments", code):
            raise duplicate("flush route segment", code)
        clash = store.query_one(
            "SELECT code FROM flush_route_segments WHERE route_code = ?"
            " AND (pipe_code = ? OR sequence_no = ?)",
            (route["code"], pipe["code"], sequence),
        )
        if clash is not None:
            raise conflict(f"route already has segment {clash['code']} at that pipe or sequence")
        store.insert_row(
            "flush_route_segments",
            {
                "code": code,
                "route_code": route["code"],
                "pipe_code": pipe["code"],
                "sequence_no": sequence,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(
            actor, "add_segment", "flush_route", str(route["code"]), f"{sequence}:{pipe['code']}"
        )
    return next(s for s in route_segments(store, str(route["code"])) if s["code"] == code)


def route_volume_m3(segments: list[Row]) -> float:
    return ranking.total(segments, "volume_m3", 3)


def sediment_band(depth_pct: float) -> str:
    if depth_pct < 5:
        return "clean"
    if depth_pct < 15:
        return "light"
    if depth_pct < 30:
        return "moderate"
    return "heavy" if depth_pct < 50 else "severe"


def sediment_verdict(row: Row) -> Row:
    depth_pct = 100.0 * float(row["sediment_depth_mm"]) / float(row["diameter_mm"])
    problems = []
    if depth_pct >= 30:
        problems.append("heavy_sediment")
    if int(row["sediment_grade"]) >= 4:
        problems.append("high_sediment_grade")
    return {
        "depth_pct_of_diameter": round(depth_pct, 2),
        "band": sediment_band(depth_pct),
        **entities.verdict_fields(problems, "acceptable"),
    }


def record_sediment(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    observed_on: str,
    sediment_depth_mm: float,
    sediment_grade: int,
    method: str,
    *,
    note: str = "",
) -> Row:
    """Record sediment depth and grade observed in one pipe."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(observed_on, "observed_on").isoformat()
    depth = specs.require_non_negative(sediment_depth_mm, "sediment_depth_mm")
    grade = specs.require_condition_grade(sediment_grade, "sediment_grade")
    method = specs.require_choice(method, specs.SEDIMENT_METHODS, "method")
    with store.transaction():
        pipe = network_assets.get_pipe(store, pipe_code)
        if depth > float(pipe["diameter_mm"]):
            raise invalid("sediment_depth_mm", "cannot exceed the pipe diameter")
        if store.exists("sediment_observations", code):
            raise duplicate("sediment observation", code)
        store.insert_row(
            "sediment_observations",
            {
                "code": code,
                "pipe_code": pipe["code"],
                "observed_on": day,
                "sediment_depth_mm": depth,
                "sediment_grade": grade,
                "method": method,
                "note": specs.optional_text(note, "note"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "record", "sediment", code, f"{pipe['code']} {depth:g}mm")
    return next(o for o in list_sediment(store, str(pipe["code"])) if o["code"] == code)


def list_sediment(
    store: Store, pipe_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    pipe = specs.optional_code(pipe_code, "pipe")
    rows = store.query_all(
        "SELECT o.*, p.diameter_mm, p.catchment_code FROM sediment_observations o"
        " JOIN pipe_segments p ON p.code = o.pipe_code"
        " WHERE (? IS NULL OR o.pipe_code = ?)"
        " AND (? IS NULL OR o.observed_on >= ?) AND (? IS NULL OR o.observed_on <= ?)"
        " ORDER BY o.observed_on, o.code",
        (pipe, pipe, *specs.optional_date_range(since, until)),
    )
    return [{**row, **sediment_verdict(row)} for row in rows]


def segments_by_route(store: Store, catchment_code: str | None = None) -> dict[str, list[Row]]:
    """Segments of every active route grouped by route, one query."""
    catchment = specs.optional_code(catchment_code, "catchment")
    rows = store.query_all(
        _SEGMENT_SELECT + " JOIN flush_routes r ON r.code = s.route_code"
        " WHERE r.status = 'active' AND (? IS NULL OR r.catchment_code = ?)"
        " ORDER BY s.route_code, s.sequence_no",
        (catchment, catchment),
    )
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["route_code"]), []).append(_dress_segment(row))
    return grouped
