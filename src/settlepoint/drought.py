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
    latest = store.latest_row("drought_observations", "plan_code", str(row["code"]), "observed_on")
    payload = {**row, "plant_code": catchment["plant_code"], "partial": latest is None}
    payload["latest_observation"] = (
        {**latest, **observation_verdict(row, latest)} if latest else None
    )
    return payload


def list_plans(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    plan_status = specs.optional_choice(status, specs.DROUGHT_PLAN_STATUSES, "status")
    rows = store.query_all(
        "SELECT code FROM drought_plans WHERE (? IS NULL OR catchment_code = ?)"
        " AND (? IS NULL OR status = ?) ORDER BY catchment_code, code",
        (catchment, catchment, plan_status, plan_status),
    )
    return [get_plan(store, str(row["code"])) for row in rows]


def record_observation(
    store: Store,
    actor: str | None,
    code: str,
    plan_code: str,
    observed_on: str,
    drought_flow_m3d: float,
    rainfall_mm: float = 0.0,
    temperature_c: float = 15.0,
    flushed: bool = False,
    note: str = "",
) -> Row:
    """Record one dated low-flow observation; verdict merged in."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(observed_on, "observed_on").isoformat()
    flow = specs.require_non_negative(drought_flow_m3d, "flow_m3d")
    rain = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 45.0:
        raise invalid("temperature_c", "must be between 0 and 45")
    if not isinstance(flushed, bool):
        raise invalid("flushed", "must be true or false")
    with store.transaction():
        plan = get_plan(store, plan_code)
        if plan["status"] != "active":
            raise conflict("drought plan is suspended; observations are refused")
        if store.exists("drought_observations", code):
            raise duplicate("drought observation", code)
        same_day = store.query_one(
            "SELECT code FROM drought_observations WHERE plan_code = ? AND observed_on = ?",
            (plan["code"], day),
        )
        if same_day is not None:
            raise conflict(f"plan already has observation {same_day['code']} on {day}")
        store.execute(
            "INSERT INTO drought_observations (code, plan_code, observed_on, flow_m3d,"
            " rainfall_mm, temperature_c, flushed, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plan["code"],
                day,
                flow,
                rain,
                temperature,
                int(flushed),
                specs.optional_text(note, "note"),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "drought_observation", code, str(plan["code"]))
    row = store.fetch_code("drought_observations", "drought observation", code)
    return {**row, **observation_verdict(plan, row)}


def list_observations(
    store: Store, plan_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    plan = specs.optional_code(plan_code, "plan")
    rows = store.query_all(
        "SELECT * FROM drought_observations WHERE (? IS NULL OR plan_code = ?)"
        " AND (? IS NULL OR observed_on >= ?) AND (? IS NULL OR observed_on <= ?)"
        " ORDER BY observed_on, code",
        (plan, plan, *specs.optional_date_range(since, until)),
    )
    plans = {str(p["code"]): p for p in store.query_all("SELECT * FROM drought_plans")}
    return [{**row, **observation_verdict(plans[str(row["plan_code"])], row)} for row in rows]


def set_stage(
    store: Store,
    actor: str | None,
    code: str,
    plan_code: str,
    target_stage: str,
    changed_on: str,
    reason: str,
) -> Row:
    """Move a plan's stage; escalation may skip, recovery is one step."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    target = specs.require_choice(target_stage, specs.DROUGHT_STAGES, "stage")
    day = specs.parse_date(changed_on, "changed_on")
    reason_text = specs.require_text(reason, "reason")
    with store.transaction():
        plan = get_plan(store, plan_code)
        if plan["status"] != "active":
            raise conflict("drought plan is suspended; stage changes are refused")
        current = str(plan["current_stage"])
        if target == current:
            raise conflict(f"drought plan is already at stage {target}")
        if STAGE_ORDER[target] < STAGE_ORDER[current] - 1:
            raise invalid("stage", "de-escalation moves one stage at a time")
        if plan["stage_since"] and day < specs.parse_date(str(plan["stage_since"]), "stage_since"):
            raise invalid("changed_on", "must not precede the current stage start")
        latest = plan["latest_observation"]
        if latest is None:
            raise conflict("stage changes need at least one observation")
        implied = STAGE_ORDER[str(latest["implied_stage"])]
        if STAGE_ORDER[target] > STAGE_ORDER[current] and implied < STAGE_ORDER[target]:
            raise conflict("latest observation does not imply the target stage")
        if STAGE_ORDER[target] < STAGE_ORDER[current] and implied > STAGE_ORDER[target]:
            raise conflict("flow has not recovered to the target stage")
        if store.exists("drought_stage_changes", code):
            raise duplicate("drought stage change", code)
        store.execute(
            "INSERT INTO drought_stage_changes (code, plan_code, changed_on,"
            " from_stage, to_stage, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plan["code"],
                day.isoformat(),
                current,
                target,
                reason_text,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.execute(
            "UPDATE drought_plans SET current_stage = ?, stage_since = ?,"
            " updated_at = ? WHERE code = ?",
            (target, day.isoformat(), specs.format_datetime(specs.now_utc()), plan["code"]),
        )
        store.audit(actor, "stage", "drought_plan", str(plan["code"]), f"{current}->{target}")
    return get_plan(store, str(plan["code"]))


def stage_history(store: Store, plan_code: str) -> list[Row]:
    plan = get_plan(store, plan_code)
    return store.query_all(
        "SELECT * FROM drought_stage_changes WHERE plan_code = ? ORDER BY changed_on, code",
        (plan["code"],),
    )


def set_plan_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.DROUGHT_PLAN_STATUSES, "status")
    with store.transaction():
        plan = get_plan(store, code)
        if plan["status"] == target:
            raise conflict(f"drought plan is already {target}")
        store.execute(
            "UPDATE drought_plans SET status = ?, updated_at = ? WHERE code = ?",
            (target, specs.format_datetime(specs.now_utc()), plan["code"]),
        )
        store.audit(
            actor, "status", "drought_plan", str(plan["code"]), f"{plan['status']}->{target}"
        )
    return get_plan(store, str(plan["code"]))
