"""Plan-versus-actual outcomes for CHP dispatch.

A plan is only useful if the day is scored against it: actual
gas, generation, heat, import, export and starts are recorded
once per plan, valued at the plan's own flat prices (the peak
window is not reconstructed, and the payload says so), and
flagged when generation, gas or heat stray beyond a stated
tolerance. Summaries stay partial until every plan in the
period has an actual, never silently complete.
"""

from __future__ import annotations

from typing import Any

from settlepoint import chp, plants, ranking, specs
from settlepoint.dispatch_engine import cents
from settlepoint.dispatch_plan import get_plan
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

VARIANCE_TOLERANCE_PCT = 10.0


def _signed_pct(actual: float, planned: float) -> float | None:
    if not planned:
        return None
    return round(100.0 * (actual - planned) / planned, 1)


def record_actual(
    store: Store,
    actor: str | None,
    plan_code: str,
    gas_used_m3: float,
    electricity_kwh: float,
    heat_kwh: float,
    import_kwh: float,
    export_kwh: float,
    starts: int,
    start_cost_cents: int = 0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    gas = specs.require_non_negative(gas_used_m3, "gas_used_m3")
    electricity = specs.require_non_negative(electricity_kwh, "electricity_kwh")
    heat = specs.require_non_negative(heat_kwh, "heat_kwh")
    imported = specs.require_non_negative(import_kwh, "import_kwh")
    exported = specs.require_non_negative(export_kwh, "export_kwh")
    if isinstance(starts, bool) or not isinstance(starts, int) or starts < 0:
        raise invalid("starts", "must be a whole number, zero or more")
    if (
        isinstance(start_cost_cents, bool)
        or not isinstance(start_cost_cents, int)
        or start_cost_cents < 0
    ):
        raise invalid("start_cost_cents", "must be whole cents, zero or more")
    with store.transaction():
        plan = store.fetch_code("dispatch_plans", "dispatch plan", plan_code)
        fuel_kwh = gas * float(plan["methane_pct"]) / 100.0 * chp.METHANE_KWH_PER_M3
        if electricity + heat > fuel_kwh:
            raise invalid("electricity_kwh", "claimed output exceeds the methane energy in the gas")
        existing = store.query_one(
            "SELECT plan_code FROM dispatch_actuals WHERE plan_code = ?", (plan["code"],)
        )
        if existing is not None:
            raise duplicate("dispatch actual", str(plan["code"]))
        store.execute(
            "INSERT INTO dispatch_actuals (plan_code, gas_used_m3, electricity_kwh,"
            " heat_kwh, import_kwh, export_kwh, starts, start_cost_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                plan["code"],
                gas,
                electricity,
                heat,
                imported,
                exported,
                starts,
                start_cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "actual",
            "dispatch_plan",
            str(plan["code"]),
            f"generation={electricity:g} kWh starts={starts}",
        )
    return variance(store, str(plan["code"]))


def variance(store: Store, plan_code: str) -> dict[str, Any]:
    plan = get_plan(store, plan_code)
    actual = store.query_one("SELECT * FROM dispatch_actuals WHERE plan_code = ?", (plan["code"],))
    base = {
        "plan_code": plan["code"],
        "plant_code": plan["plant_code"],
        "plan_on": plan["plan_on"],
        "planned_generation_kwh": plan["generation_kwh"],
        "planned_gas_m3": plan["gas_used_m3"],
        "planned_net_cents": plan["net_cents"],
        "tolerance_pct": VARIANCE_TOLERANCE_PCT,
        "valued_at": "plan flat prices; peak window not reconstructed",
    }
    if actual is None:
        return {
            **base,
            "actual": None,
            "problems": ["actual_missing"],
            "within_tolerance": False,
            "partial": True,
        }
    actual_net = (
        cents(float(actual["export_kwh"]) * int(plan["export_millicents_per_kwh"]))
        + cents(
            min(float(actual["heat_kwh"]), float(plan["heat_demand_kwh"]))
            * int(plan["heat_value_millicents_per_kwh"])
        )
        - cents(float(actual["import_kwh"]) * int(plan["import_millicents_per_kwh"]))
        - int(actual["start_cost_cents"])
    )
    generation_pct = _signed_pct(float(actual["electricity_kwh"]), float(plan["generation_kwh"]))
    gas_pct = _signed_pct(float(actual["gas_used_m3"]), float(plan["gas_used_m3"]))
    heat_pct = _signed_pct(float(actual["heat_kwh"]), float(plan["heat_useful_kwh"]))
    problems = []
    if generation_pct is not None and generation_pct < -VARIANCE_TOLERANCE_PCT:
        problems.append("generation_shortfall")
    if gas_pct is not None and gas_pct > VARIANCE_TOLERANCE_PCT:
        problems.append("gas_overrun")
    if heat_pct is not None and heat_pct < -VARIANCE_TOLERANCE_PCT:
        problems.append("heat_shortfall")
    return {
        **base,
        "actual": actual,
        "actual_net_cents": actual_net,
        "net_variance_cents": actual_net - int(plan["net_cents"]),
        "generation_variance_pct": generation_pct,
        "gas_variance_pct": gas_pct,
        "heat_variance_pct": heat_pct,
        "start_variance": int(actual["starts"]) - int(plan["start_count"]),
        "problems": problems,
        "within_tolerance": not problems,
        "partial": False,
    }


def dispatch_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Planned value and actual coverage for one plant over a period."""
    plant = plants.get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    row = store.query_one_required(
        "SELECT COUNT(p.code) AS plans, COUNT(a.plan_code) AS actuals,"
        " COALESCE(SUM(p.generation_kwh), 0) AS planned_generation_kwh,"
        " COALESCE(SUM(p.gas_used_m3), 0) AS planned_gas_m3,"
        " COALESCE(SUM(p.unmet_heat_kwh), 0) AS unmet_heat_kwh,"
        " COALESCE(SUM(p.net_cents), 0) AS planned_net_cents,"
        " COALESCE(SUM(a.electricity_kwh), 0) AS actual_generation_kwh,"
        " COALESCE(SUM(a.gas_used_m3), 0) AS actual_gas_m3"
        " FROM dispatch_plans p LEFT JOIN dispatch_actuals a ON a.plan_code = p.code"
        " WHERE p.plant_code = ? AND p.plan_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    plans = int(row["plans"])
    planned_gas = float(row["planned_gas_m3"])
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "plans": plans,
        "actuals": int(row["actuals"]),
        "actual_coverage_pct": ranking.pct(int(row["actuals"]), plans),
        "planned_generation_kwh": round(float(row["planned_generation_kwh"]), 1),
        "actual_generation_kwh": round(float(row["actual_generation_kwh"]), 1),
        "planned_gas_m3": round(planned_gas, 1),
        "actual_gas_m3": round(float(row["actual_gas_m3"]), 1),
        "unmet_heat_kwh": round(float(row["unmet_heat_kwh"]), 1),
        "planned_net_cents": int(row["planned_net_cents"]),
        "net_cents_per_gas_m3": round(int(row["planned_net_cents"]) / planned_gas, 2)
        if planned_gas
        else None,
        "partial": plans == 0 or int(row["actuals"]) < plans,
    }


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by planned net value per cubic metre of gas."""
    return ranking.compare_plants(
        store, since, until, dispatch_summary, "net_cents_per_gas_m3", "best_net_value"
    )
