"""Drought and low-flow management for sewer catchments.

A plan pins normal flow and falling stage thresholds; observations
are judged against them and the trunk's self-cleansing velocity,
so flushing is velocity-triggered. De-escalation is one step.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
STAGE_ORDER = {stage: index for index, stage in enumerate(specs.DROUGHT_STAGES)}
DRY_DAY_RAINFALL_MM = 1.0


def stage_for_flow(plan: Row, drought_flow_m3d: float) -> str:
    """Stage a flow implies under the plan's falling thresholds."""
    if drought_flow_m3d <= float(plan["severe_flow_m3d"]):
        return "severe"
    if drought_flow_m3d <= float(plan["restriction_flow_m3d"]):
        return "restriction"
    if drought_flow_m3d <= float(plan["watch_flow_m3d"]):
        return "watch"
    return "normal"


def trunk_velocity_ms(plan: Row, drought_flow_m3d: float) -> float:
    """Mean velocity in the trunk sewer at a daily flow volume."""
    diameter_m = int(plan["trunk_diameter_mm"]) / 1000.0
    area_m2 = math.pi * (diameter_m / 2.0) ** 2
    return (drought_flow_m3d / 86400.0) / area_m2


def observation_verdict(plan: Row, obs: Row) -> Row:
    """Derived low-flow risks for one dated observation row."""
    flow = float(obs["flow_m3d"])
    ratio = flow / float(plan["normal_flow_m3d"])
    velocity = trunk_velocity_ms(plan, flow)
    minimum = float(plan["min_velocity_ms"])
    sediment = "high" if velocity < 0.5 * minimum else ("moderate" if velocity < minimum else "low")
    temperature = float(obs["temperature_c"])
    odour = (
        "high"
        if ratio <= 0.5 and temperature >= 20.0
        else ("moderate" if ratio <= 0.75 and temperature >= 15.0 else "low")
    )
    problems = [
        name
        for name, hit in (
            ("sediment_deposition", sediment == "high"),
            ("septicity_odour", odour == "high"),
            ("no_flow_recorded", flow == 0),
        )
        if hit
    ]
    return {
        "flow_ratio_pct": ranking.pct(flow, float(plan["normal_flow_m3d"])),
        "implied_stage": stage_for_flow(plan, flow),
        "velocity_ms": round(velocity, 3),
        "sediment_risk": sediment,
        "odour_risk": odour,
        "flushing_due": velocity < minimum and not int(obs["flushed"]),
        "problems": problems,
    }


def create_plan(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    normal_flow_m3d: float,
    watch_flow_m3d: float,
    restriction_flow_m3d: float,
    severe_flow_m3d: float,
    trunk_diameter_mm: int,
    *,
    min_velocity_ms: float = 0.75,
    expected_per_capita_lpd: float = 150.0,
) -> Row:
    """Create the one drought plan a catchment carries."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    normal = specs.require_positive(normal_flow_m3d, "normal_flow_m3d")
    watch = specs.require_positive(watch_flow_m3d, "watch_flow_m3d")
    restriction = specs.require_positive(restriction_flow_m3d, "restriction_flow_m3d")
    severe = specs.require_positive(severe_flow_m3d, "severe_flow_m3d")
    if not severe < restriction < watch < normal:
        raise invalid(
            "severe_flow_m3d", "thresholds must rise severe < restriction < watch < normal"
        )
    diameter = specs.require_positive_int(trunk_diameter_mm, "trunk_diameter_mm")
    velocity = specs.require_positive_at_most(min_velocity_ms, "min_velocity_ms", 3.0)
    per_capita = specs.require_positive_at_most(
        expected_per_capita_lpd, "expected_per_capita_lpd", 1000.0
    )
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        if store.exists("drought_plans", code):
            raise duplicate("drought plan", code)
        existing = store.query_one(
            "SELECT code FROM drought_plans WHERE catchment_code = ?", (catchment["code"],)
        )
        if existing is not None:
            raise conflict(f"catchment already has drought plan {existing['code']}")
        now = specs.format_datetime(specs.now_utc())
        store.insert_row(
            "drought_plans",
            {
                "code": code,
                "catchment_code": catchment["code"],
                "normal_flow_m3d": normal,
                "watch_flow_m3d": watch,
                "restriction_flow_m3d": restriction,
                "severe_flow_m3d": severe,
                "trunk_diameter_mm": diameter,
                "min_velocity_ms": velocity,
                "expected_per_capita_lpd": per_capita,
                "created_at": now,
                "updated_at": now,
            },
        )
        store.audit(actor, "create", "drought_plan", code, f"catchment={catchment['code']}")
    return get_plan(store, code)


def get_plan(store: Store, code: str) -> Row:
    row = store.fetch_code("drought_plans", "drought plan", code)
    catchment = get_catchment(store, str(row["catchment_code"]))
    latest = store.latest_row("drought_observations", "plan_code", code, "observed_on")
    payload = {**row, "plant_code": catchment["plant_code"], "partial": latest is None}
    payload["latest_observation"] = (
        {**latest, **observation_verdict(row, latest)} if latest else None
    )
    return payload
