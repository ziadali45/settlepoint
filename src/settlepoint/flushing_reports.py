"""Flush events and whether flushing actually worked.

An event records the water used, the cleansing velocity reached
and sediment depth before and after. Effectiveness compares
blockage-caused overflow events in the catchment over the
flushing period with the equally long period before it, so a
route flushed into a quiet season does not claim credit for
weather. Summary, trend and catchment comparison close the loop.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import entity_readings, flushing, flushing_programme, network, ranking, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
_EVENT_SELECT = (
    "SELECT e.*, r.catchment_code, r.target_velocity_m_s,"
    " COALESCE((SELECT SUM(p.length_m) FROM flush_route_segments s"
    "  JOIN pipe_segments p ON p.code = s.pipe_code"
    "  WHERE s.route_code = e.route_code), 0) AS route_length_m"
    " FROM flush_events e JOIN flush_routes r ON r.code = e.route_code"
)


def _event_verdict(row: Row) -> Row:
    before = float(row["sediment_before_mm"])
    after = float(row["sediment_after_mm"])
    removal = ranking.pct(before - after, before, 2)
    problems = []
    if float(row["velocity_m_s"]) < float(row["target_velocity_m_s"]):
        problems.append("velocity_below_target")
    if after > before:
        problems.append("sediment_increased")
    elif before > 0 and removal is not None and removal < 20:
        problems.append("low_sediment_removal")
    length = float(row["route_length_m"])
    return {
        "sediment_removal_pct": removal,
        "meets_velocity_target": float(row["velocity_m_s"]) >= float(row["target_velocity_m_s"]),
        "water_litres_per_metre": (
            round(1000.0 * float(row["water_volume_m3"]) / length, 2) if length else None
        ),
        "cost_per_kg_removed_cents": (
            round(int(row["cost_cents"]) / float(row["sediment_removed_kg"]), 2)
            if float(row["sediment_removed_kg"]) > 0
            else None
        ),
        **entity_readings.verdict_fields(problems, "effective"),
    }


def record_event(
    store: Store,
    actor: str | None,
    code: str,
    route_code: str,
    flushed_on: str,
    water_volume_m3: float,
    duration_min: float,
    velocity_m_s: float,
    sediment_removed_kg: float,
    sediment_before_mm: float,
    sediment_after_mm: float,
    crew_hours: float,
    cost_cents: int,
    *,
    note: str = "",
) -> Row:
    """Record one completed flush of an active, segmented route."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    values = {
        "flushed_on": specs.parse_date(flushed_on, "flushed_on").isoformat(),
        "water_volume_m3": specs.require_positive(water_volume_m3, "water_volume_m3"),
        "duration_min": specs.require_positive(duration_min, "duration_min"),
        "velocity_m_s": specs.require_positive_at_most(velocity_m_s, "velocity_m_s", 5.0),
        "sediment_removed_kg": specs.require_non_negative(
            sediment_removed_kg, "sediment_removed_kg"
        ),
        "sediment_before_mm": specs.require_non_negative(sediment_before_mm, "sediment_before_mm"),
        "sediment_after_mm": specs.require_non_negative(sediment_after_mm, "sediment_after_mm"),
        "crew_hours": specs.require_positive(crew_hours, "crew_hours"),
        "cost_cents": specs.require_non_negative_int(cost_cents, "cost_cents"),
        "note": specs.optional_text(note, "note"),
    }
    with store.transaction():
        route = flushing.get_route(store, route_code)
        if route["status"] != "active":
            raise conflict(f"flush route {route['code']} is {route['status']}, not active")
        if int(route["segments"]) == 0:
            raise conflict(f"flush route {route['code']} has no segments to flush")
        if store.exists("flush_events", code):
            raise duplicate("flush event", code)
        store.insert_row(
            "flush_events",
            {
                "code": code,
                "route_code": route["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "flush", "flush_route", str(route["code"]), str(values["flushed_on"]))
    return next(e for e in list_events(store, str(route["code"])) if e["code"] == code)


def list_events(
    store: Store,
    route_code: str | None = None,
    catchment_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    route = specs.optional_code(route_code, "route")
    catchment = specs.optional_code(catchment_code, "catchment")
    rows = store.query_all(
        _EVENT_SELECT
        + " WHERE (? IS NULL OR e.route_code = ?) AND (? IS NULL OR r.catchment_code = ?)"
        " AND (? IS NULL OR e.flushed_on >= ?) AND (? IS NULL OR e.flushed_on <= ?)"
        " ORDER BY e.flushed_on, e.code",
        (route, route, catchment, catchment, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_event_verdict(row)} for row in rows]


def _blockages(store: Store, catchment_code: str, since: str, until: str) -> int:
    row = store.query_one_required(
        "SELECT COUNT(*) AS n FROM overflow_events WHERE catchment_code = ?"
        " AND cause = 'blockage' AND date(started_at) BETWEEN ? AND ?",
        (catchment_code, since, until),
    )
    return int(row["n"])


def flushing_effectiveness(store: Store, route_code: str, since: str, until: str) -> Row:
    """Sediment removal and repeat-blockage change for one route."""
    start, end = specs.require_date_range(since, until)
    route = flushing.get_route(store, route_code)
    events = list_events(store, str(route["code"]), None, start, end)
    window_days = (specs.parse_date(end, "until") - specs.parse_date(start, "since")).days + 1
    prior_until = specs.parse_date(start, "since") - timedelta(days=1)
    prior_since = prior_until - timedelta(days=window_days - 1)
    catchment = str(route["catchment_code"])
    current = _blockages(store, catchment, start, end)
    prior = _blockages(store, catchment, prior_since.isoformat(), prior_until.isoformat())
    removals = ranking.optional_values(events, "sediment_removal_pct")
    sediment_kg = ranking.total(events, "sediment_removed_kg")
    cost = sum(int(e["cost_cents"]) for e in events)
    return {
        "route_code": route["code"],
        "catchment_code": catchment,
        "since": start,
        "until": end,
        "events": len(events),
        "effective_events": sum(1 for e in events if e["effective"]),
        "mean_sediment_removal_pct": ranking.mean(removals, 2),
        "sediment_removed_kg": sediment_kg,
        "water_volume_m3": ranking.total(events, "water_volume_m3"),
        "crew_hours": ranking.total(events, "crew_hours"),
        "cost_cents": cost,
        "cost_per_kg_removed_cents": round(cost / sediment_kg, 2) if sediment_kg else None,
        "velocity_target_met_pct": ranking.pct(
            sum(1 for e in events if e["meets_velocity_target"]), len(events)
        ),
        "blockages_prior": prior,
        "blockages_current": current,
        "prior_since": prior_since.isoformat(),
        "prior_until": prior_until.isoformat(),
        "blockage_reduction_pct": ranking.pct(prior - current, prior),
        "partial": not events,
    }


def flushing_summary(
    store: Store,
    catchment_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
    as_of: str | None = None,
) -> Row:
    """Route fleet, flushing totals and overdue routes at a glance."""
    routes = flushing.list_routes(store, catchment_code)
    events = list_events(store, None, catchment_code, since, until)
    schedule = flushing_programme.flushing_schedule(store, catchment_code, as_of)
    removals = ranking.optional_values(events, "sediment_removal_pct")
    risks = ranking.optional_values(schedule["routes"], "risk_score")
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "as_of": schedule["as_of"],
        "routes": len(routes),
        "active_routes": sum(1 for r in routes if r["status"] == "active"),
        "segments": sum(int(r["segments"]) for r in routes),
        "total_length_m": round(sum(float(r["total_length_m"]) for r in routes), 2),
        "events": len(events),
        "effective_events": sum(1 for e in events if e["effective"]),
        "mean_sediment_removal_pct": ranking.mean(removals, 2),
        "sediment_removed_kg": ranking.total(events, "sediment_removed_kg"),
        "water_volume_m3": ranking.total(events, "water_volume_m3"),
        "crew_hours": ranking.total(events, "crew_hours"),
        "cost_cents": sum(int(e["cost_cents"]) for e in events),
        "mean_risk_score": ranking.mean(risks, 2),
        "overdue_routes": schedule["overdue"],
        "partial": not routes or schedule["partial"],
    }


def flushing_trend(store: Store, catchment_code: str | None = None) -> Row:
    """Monthly flush count, removal, water and cost."""
    events = list_events(store, None, catchment_code)
    months = []
    for month, rows in ranking.monthly_groups(events, "flushed_on"):
        months.append(
            {
                "month": month,
                "events": len(rows),
                "mean_sediment_removal_pct": ranking.mean(
                    ranking.optional_values(rows, "sediment_removal_pct"), 2
                ),
                "sediment_removed_kg": ranking.total(rows, "sediment_removed_kg"),
                "water_volume_m3": ranking.total(rows, "water_volume_m3"),
                "cost_cents": sum(int(r["cost_cents"]) for r in rows),
            }
        )
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "months": months,
        "partial": not months,
    }


def flushing_compare(store: Store, since: str, until: str) -> Row:
    """Rank catchments by mean sediment removal over one period."""
    start, end = specs.require_date_range(since, until)
    events = list_events(store, None, None, start, end)
    window_days = (specs.parse_date(end, "until") - specs.parse_date(start, "since")).days + 1
    prior_until = specs.parse_date(start, "since") - timedelta(days=1)
    prior_since = prior_until - timedelta(days=window_days - 1)
    blockage_rows = store.query_all(
        "SELECT catchment_code,"
        " SUM(CASE WHEN date(started_at) BETWEEN ? AND ? THEN 1 ELSE 0 END) AS current_n,"
        " SUM(CASE WHEN date(started_at) BETWEEN ? AND ? THEN 1 ELSE 0 END) AS prior_n"
        " FROM overflow_events WHERE cause = 'blockage'"
        " AND date(started_at) BETWEEN ? AND ? GROUP BY catchment_code",
        (
            start,
            end,
            prior_since.isoformat(),
            prior_until.isoformat(),
            prior_since.isoformat(),
            end,
        ),
    )
    blockages = {str(r["catchment_code"]): r for r in blockage_rows}
    entries = []
    for catchment in network.list_catchments(store):
        code = str(catchment["code"])
        own = [e for e in events if e["catchment_code"] == code]
        counts = blockages.get(code, {"current_n": 0, "prior_n": 0})
        entries.append(
            {
                "catchment_code": code,
                "plant_code": catchment["plant_code"],
                "events": len(own),
                "mean_sediment_removal_pct": ranking.mean(
                    ranking.optional_values(own, "sediment_removal_pct"), 2
                ),
                "sediment_removed_kg": ranking.total(own, "sediment_removed_kg"),
                "water_volume_m3": ranking.total(own, "water_volume_m3"),
                "cost_cents": sum(int(e["cost_cents"]) for e in own),
                "blockages_prior": int(counts["prior_n"]),
                "blockages_current": int(counts["current_n"]),
                "blockage_reduction_pct": ranking.pct(
                    int(counts["prior_n"]) - int(counts["current_n"]), int(counts["prior_n"])
                ),
                "partial": not own,
            }
        )
    entries.sort(
        key=lambda e: (
            e["mean_sediment_removal_pct"] is None,
            -float(e["mean_sediment_removal_pct"] or 0.0),
            str(e["catchment_code"]),
        )
    )
    best = entries[0]["catchment_code"] if entries and not entries[0]["partial"] else None
    return {
        "since": start,
        "until": end,
        "catchments": entries,
        "best_catchment": best,
        "partial": not entries or any(e["partial"] for e in entries),
    }
