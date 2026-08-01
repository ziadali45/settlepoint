"""Pump efficiency curves and duty-selection model.

Stations and duty points stay in ``pump_energy``; this module
owns curve points, interpolated efficiency and the selection
maths optimisation runs evaluate. Hydraulic power is
rho*g*Q*H/efficiency with rho*g = 9.81 kN/m3, so curve
efficiency determines predicted power; measured curve power is
only a check against it.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict
from settlepoint.pump_energy import get_duty_point
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def hydraulic_power_kw(flow_m3h: float, head_m: float, efficiency_pct: float) -> float:
    """Shaft power for a flow/head at a stated wire-to-water efficiency."""
    return 9.81 * (flow_m3h / 3600.0) * head_m / (efficiency_pct / 100.0)


def add_curve_point(
    store: Store,
    actor: str | None,
    duty_code: str,
    flow_m3h: float,
    head_m: float,
    efficiency_pct: float,
    *,
    measured_power_kw: float | None = None,
) -> Row:
    """Add or replace one efficiency-curve point on a duty point."""
    actor = require_actor(actor)
    flow = specs.require_positive(flow_m3h, "flow_m3h")
    head = specs.require_positive(head_m, "head_m")
    efficiency = specs.require_positive_at_most(efficiency_pct, "efficiency_pct", 100.0)
    measured = None
    if measured_power_kw is not None:
        measured = specs.require_positive(measured_power_kw, "measured_power_kw")
    with store.transaction():
        duty = get_duty_point(store, duty_code)
        if duty["status"] == "retired":
            raise conflict("a retired duty point cannot take curve points")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO pump_curve_points (duty_code, flow_m3h, head_m,"
            " efficiency_pct, measured_power_kw, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (duty_code, flow_m3h) DO UPDATE SET"
            " head_m = excluded.head_m, efficiency_pct = excluded.efficiency_pct,"
            " measured_power_kw = excluded.measured_power_kw",
            (duty["code"], flow, head, efficiency, measured, now),
        )
        store.audit(actor, "curve_point", "pump_duty_point", str(duty["code"]), f"{flow:g}")
    return next(p for p in list_curve_points(store, str(duty["code"])) if p["flow_m3h"] == flow)


def list_curve_points(store: Store, duty_code: str) -> list[Row]:
    duty = get_duty_point(store, duty_code)
    rows = store.query_all(
        "SELECT * FROM pump_curve_points WHERE duty_code = ? ORDER BY flow_m3h", (duty["code"],)
    )
    points = []
    for row in rows:
        predicted = hydraulic_power_kw(
            float(row["flow_m3h"]), float(row["head_m"]), float(row["efficiency_pct"])
        )
        measured = row["measured_power_kw"]
        points.append(
            {
                **row,
                "predicted_power_kw": round(predicted, 3),
                "measured_deviation_pct": (
                    round(100.0 * (float(measured) - predicted) / predicted, 2)
                    if measured is not None
                    else None
                ),
                "specific_energy_kwh_per_m3": round(predicted / float(row["flow_m3h"]), 6),
            }
        )
    return points


def efficiency_at(points: list[Row], flow_m3h: float) -> float:
    """Linearly interpolated efficiency, clamped at the curve ends."""
    ordered = sorted(points, key=lambda p: float(p["flow_m3h"]))
    if flow_m3h <= float(ordered[0]["flow_m3h"]):
        return float(ordered[0]["efficiency_pct"])
    if flow_m3h >= float(ordered[-1]["flow_m3h"]):
        return float(ordered[-1]["efficiency_pct"])
    for lower, upper in pairwise(ordered):
        low_flow, high_flow = float(lower["flow_m3h"]), float(upper["flow_m3h"])
        if low_flow <= flow_m3h <= high_flow:
            span = high_flow - low_flow
            share = (flow_m3h - low_flow) / span if span else 0.0
            return float(lower["efficiency_pct"]) + share * (
                float(upper["efficiency_pct"]) - float(lower["efficiency_pct"])
            )
    return float(ordered[-1]["efficiency_pct"])  # pragma: no cover - clamped above
