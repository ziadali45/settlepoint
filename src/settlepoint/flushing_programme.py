"""Flushing programme: sediment risk, scheduling and budgeting.

Risk blends the length-weighted segment score with the worst
segment, so one badly silted length cannot hide inside a long
clean route. High risk shortens the effective interval: at a
risk score of 70 or more the route is due twice as often, at
40 or more every three-quarters of the stated interval.
Criticality weights priority, not the underlying sediment risk.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from settlepoint import flushing, specs
from settlepoint.store import Store

Row = dict[str, Any]
FLUSH_VOLUMES = 3.0
DUE_SOON_DAYS = 14


def segment_risk_score(segment: Row, observation: Row | None) -> float | None:
    """0-100 sediment risk for one segment; None when unobserved.

    Depth share of the bore contributes up to 60, observer grade
    up to 25, a flat gradient 10 and a bore under 225 mm 5.
    """
    if observation is None:
        return None
    depth_pct = float(observation["depth_pct_of_diameter"])
    score = min(depth_pct, 50.0) / 50.0 * 60.0
    score += (int(observation["sediment_grade"]) - 1) / 4.0 * 25.0
    score += 10.0 if segment["flat"] else 0.0
    score += 5.0 if int(segment["diameter_mm"]) < 225 else 0.0
    return round(score, 2)


def risk_band(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score < 25:
        return "low"
    if score < 50:
        return "moderate"
    return "high" if score < 75 else "severe"


def _risk_payload(route: Row, segments: list[Row], latest: dict[str, Row], as_of: date) -> Row:
    entries = []
    for segment in segments:
        found = latest.get(str(segment["pipe_code"]))
        score = segment_risk_score(segment, found)
        entries.append(
            {
                "pipe_code": segment["pipe_code"],
                "sequence_no": segment["sequence_no"],
                "length_m": segment["length_m"],
                "diameter_mm": segment["diameter_mm"],
                "gradient_pct": segment["gradient_pct"],
                "flat": segment["flat"],
                "observed_on": found["observed_on"] if found else None,
                "depth_pct_of_diameter": found["depth_pct_of_diameter"] if found else None,
                "sediment_grade": found["sediment_grade"] if found else None,
                "risk_score": score,
                "band": risk_band(score),
            }
        )
    scored = [e for e in entries if e["risk_score"] is not None]
    weighted = None
    if scored:
        weighted = round(
            sum(float(e["risk_score"]) * float(e["length_m"]) for e in scored)
            / sum(float(e["length_m"]) for e in scored),
            2,
        )
    worst = max(scored, key=lambda e: float(e["risk_score"]), default=None)
    risk = (
        round(0.6 * weighted + 0.4 * float(worst["risk_score"]), 2)
        if worst is not None and weighted is not None
        else None
    )
    weight = flushing.CRITICALITY_WEIGHT[str(route["criticality"])]
    return {
        "route_code": route["code"],
        "catchment_code": route["catchment_code"],
        "criticality": route["criticality"],
        "as_of": as_of.isoformat(),
        "segments": entries,
        "observed_segments": len(scored),
        "weighted_risk_score": weighted,
        "worst_pipe_code": worst["pipe_code"] if worst else None,
        "worst_risk_score": worst["risk_score"] if worst else None,
        "risk_score": risk,
        "band": risk_band(risk),
        "priority_score": round(min(100.0, risk * weight), 2) if risk is not None else None,
        "partial": not segments or len(scored) < len(segments),
    }


def _latest_sediment(store: Store, route_code: str | None, as_of: date) -> dict[str, Row]:
    """Latest observation per pipe, one query for one or all routes."""
    rows = store.query_all(
        "SELECT o.*, p.diameter_mm FROM sediment_observations o"
        " JOIN flush_route_segments s ON s.pipe_code = o.pipe_code"
        " JOIN pipe_segments p ON p.code = o.pipe_code"
        " WHERE (? IS NULL OR s.route_code = ?) AND o.observed_on <= ?"
        " ORDER BY o.pipe_code, o.observed_on DESC, o.code DESC",
        (route_code, route_code, as_of.isoformat()),
    )
    latest: dict[str, Row] = {}
    for row in rows:
        latest.setdefault(str(row["pipe_code"]), {**row, **flushing.sediment_verdict(row)})
    return latest


def route_risk(store: Store, route_code: str, as_of: str | None = None) -> Row:
    """Length-weighted and worst-segment sediment risk for a route."""
    reference = specs.as_of_day(as_of)
    route = flushing.get_route(store, route_code)
    segments = flushing.route_segments(store, str(route["code"]))
    latest = _latest_sediment(store, str(route["code"]), reference)
    return _risk_payload(route, segments, latest, reference)


def effective_interval_days(interval_days: int, risk_score: float | None) -> int:
    if risk_score is not None and risk_score >= 70:
        factor = 0.5
    elif risk_score is not None and risk_score >= 40:
        factor = 0.75
    else:
        factor = 1.0
    return math.ceil(interval_days * factor)


def _schedule_entries(store: Store, catchment_code: str | None, as_of: date) -> list[Row]:
    """Active routes with risk, due state and resource estimates.

    Four set-based queries cover every route: routes, segments,
    latest sediment and last flush, however many routes exist.
    """
    routes = flushing.list_routes(store, catchment_code, "active")
    grouped = flushing.segments_by_route(store, catchment_code)
    latest = _latest_sediment(store, None, as_of)
    last_rows = store.query_all(
        "SELECT route_code, MAX(flushed_on) AS last_flushed_on FROM flush_events"
        " WHERE flushed_on <= ? GROUP BY route_code",
        (as_of.isoformat(),),
    )
    last_flush = {str(r["route_code"]): r["last_flushed_on"] for r in last_rows}
    entries = []
    for route in routes:
        segments = grouped.get(str(route["code"]), [])
        risk = _risk_payload(route, segments, latest, as_of)
        interval = effective_interval_days(int(route["interval_days"]), risk["risk_score"])
        last = last_flush.get(str(route["code"]))
        next_due = (
            specs.parse_date(str(last), "flushed_on") + timedelta(days=interval) if last else None
        )
        days_until = (next_due - as_of).days if next_due else None
        if next_due is None:
            state = "never_flushed"
        elif days_until is not None and days_until < 0:
            state = "overdue"
        elif days_until is not None and days_until <= DUE_SOON_DAYS:
            state = "due_soon"
        else:
            state = "scheduled"
        volume = flushing.route_volume_m3(segments)
        entries.append(
            {
                "route_code": route["code"],
                "catchment_code": route["catchment_code"],
                "criticality": route["criticality"],
                "segments": len(segments),
                "total_length_m": route["total_length_m"],
                "risk_score": risk["risk_score"],
                "band": risk["band"],
                "priority_score": risk["priority_score"],
                "interval_days": route["interval_days"],
                "effective_interval_days": interval,
                "last_flushed_on": last,
                "next_due_on": next_due.isoformat() if next_due else None,
                "days_until_due": days_until,
                "days_overdue": -days_until if days_until is not None and days_until < 0 else 0,
                "state": state,
                "estimated_water_m3": round(FLUSH_VOLUMES * volume, 2),
                "estimated_crew_hours": round(
                    int(route["crew_size"])
                    * (float(route["total_length_m"]) / 500.0 + 0.5 * len(segments)),
                    2,
                ),
                "partial": risk["partial"],
            }
        )
    entries.sort(
        key=lambda e: (
            e["priority_score"] is None,
            -float(e["priority_score"] or 0.0),
            str(e["route_code"]),
        )
    )
    return entries


def flushing_schedule(
    store: Store, catchment_code: str | None = None, as_of: str | None = None
) -> Row:
    """Every active route by priority, with due state and estimates."""
    reference = specs.as_of_day(as_of)
    entries = _schedule_entries(store, catchment_code, reference)
    return {
        "as_of": reference.isoformat(),
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "routes": entries,
        "overdue": [e["route_code"] for e in entries if e["state"] in ("overdue", "never_flushed")],
        "partial": not entries or any(e["partial"] for e in entries),
    }


def flushing_due(
    store: Store, catchment_code: str | None = None, within_days: int = 30, as_of: str | None = None
) -> Row:
    """Routes never flushed, overdue, or due within the horizon."""
    reference = specs.as_of_day(as_of)
    horizon = specs.require_within_days(within_days)
    entries = [
        e
        for e in _schedule_entries(store, catchment_code, reference)
        if e["state"] in ("never_flushed", "overdue")
        or (e["days_until_due"] is not None and int(e["days_until_due"]) <= horizon)
    ]
    return {
        "as_of": reference.isoformat(),
        "within_days": horizon,
        "due": entries,
        "overdue": sum(1 for e in entries if e["state"] in ("never_flushed", "overdue")),
        "partial": any(e["partial"] for e in entries),
    }


def flushing_budget(
    store: Store,
    horizon_days: int,
    water_cost_cents_per_m3: int,
    crew_cost_cents_per_hour: int,
    catchment_code: str | None = None,
    as_of: str | None = None,
) -> Row:
    """Water, crew and cost to flush everything due in the horizon."""
    horizon = specs.require_int_between(horizon_days, "horizon_days", 1, 365)
    water_rate = specs.require_non_negative_int(water_cost_cents_per_m3, "water_cost_cents_per_m3")
    crew_rate = specs.require_non_negative_int(crew_cost_cents_per_hour, "crew_cost_cents_per_hour")
    due = flushing_due(store, catchment_code, horizon, as_of)
    water = round(sum(float(e["estimated_water_m3"]) for e in due["due"]), 2)
    crew_hours = round(sum(float(e["estimated_crew_hours"]) for e in due["due"]), 2)
    water_cost = round(water * water_rate)
    crew_cost = round(crew_hours * crew_rate)
    return {
        "as_of": due["as_of"],
        "horizon_days": horizon,
        "routes_due": len(due["due"]),
        "route_codes": [e["route_code"] for e in due["due"]],
        "estimated_water_m3": water,
        "estimated_crew_hours": crew_hours,
        "water_cost_cents": water_cost,
        "crew_cost_cents": crew_cost,
        "total_cost_cents": water_cost + crew_cost,
        "partial": due["partial"],
    }
