"""Dispatch plans: priced hourly schedules stored for later variance.

A plan snapshots its inputs (gas, methane, demands, prices) and
its derived totals, so plan-versus-actual reporting in
``dispatch_outcomes`` never has to guess what was assumed.
Allocation itself lives in ``dispatch_engine``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.dispatch_engine import HOURS, Prices, blocks, cents
from settlepoint.store import Store


def _totals(
    slots: list[dict[str, Any]],
    units: list[dict[str, Any]],
    heat_demand_kwh: float,
    site_demand_kwh: float,
    prices: Prices,
) -> dict[str, Any]:
    generation = [0.0] * HOURS
    heat_made = [0.0] * HOURS
    for slot in slots:
        generation[int(slot["hour"])] += float(slot["electricity_kwh"])
        heat_made[int(slot["hour"])] += float(slot["heat_kwh"])
    site_hour, heat_hour = site_demand_kwh / HOURS, heat_demand_kwh / HOURS
    import_kwh = sum(max(site_hour - made, 0.0) for made in generation)
    export_kwh = sum(max(made - site_hour, 0.0) for made in generation)
    heat_useful = sum(min(made, heat_hour) for made in heat_made)
    starts, start_cost = 0, 0
    for unit in units:
        unit_blocks = blocks([s for s in slots if s["unit_code"] == unit["code"]])
        starts += len(unit_blocks)
        start_cost += len(unit_blocks) * int(unit["start_cost_cents"])
    import_cost = cents(
        sum(max(site_hour - generation[h], 0.0) * prices.import_at(h) for h in range(HOURS))
    )
    export_revenue = cents(export_kwh * prices.export_mc)
    heat_value = cents(heat_useful * prices.heat_mc)
    return {
        "generation_kwh": round(sum(generation), 1),
        "heat_useful_kwh": round(heat_useful, 1),
        "unmet_heat_kwh": round(max(heat_demand_kwh - heat_useful, 0.0), 1),
        "gas_used_m3": round(sum(float(s["gas_m3"]) for s in slots), 3),
        "import_kwh": round(import_kwh, 1),
        "export_kwh": round(export_kwh, 1),
        "start_count": starts,
        "start_cost_cents": start_cost,
        "import_cost_cents": import_cost,
        "export_revenue_cents": export_revenue,
        "heat_value_cents": heat_value,
        "net_cents": export_revenue + heat_value - import_cost - start_cost,
    }


def _payload(
    header: dict[str, Any], slots: list[dict[str, Any]], excluded: list[str]
) -> dict[str, Any]:
    prices = Prices(
        int(header["import_millicents_per_kwh"]),
        int(header["export_millicents_per_kwh"]),
        int(header["heat_value_millicents_per_kwh"]),
        header["peak_import_millicents_per_kwh"],
        header["peak_start_hour"],
        header["peak_end_hour"],
    )
    site_hour = float(header["site_demand_kwh"]) / HOURS
    problems = []
    if float(header["unmet_heat_kwh"]) > 0:
        problems.append("unmet_heat")
    if not slots:
        problems.append("no_generation")
    clean = [
        {
            key: slot[key]
            for key in ("unit_code", "hour", "load_kw", "electricity_kwh", "heat_kwh", "gas_m3")
        }
        for slot in slots
    ]
    return {
        **header,
        "slots": clean,
        "excluded_units": excluded,
        "heat_produced_kwh": round(sum(float(s["heat_kwh"]) for s in slots), 1),
        "gas_remaining_m3": round(
            float(header["gas_available_m3"]) - float(header["gas_used_m3"]), 3
        ),
        "baseline_import_cost_cents": cents(
            sum(site_hour * prices.import_at(h) for h in range(HOURS))
        ),
        "problems": problems,
        "partial": not slots,
    }


def get_plan(store: Store, code: str) -> dict[str, Any]:
    header = store.fetch_code("dispatch_plans", "dispatch plan", code)
    slots = store.query_all(
        "SELECT unit_code, hour, load_kw, electricity_kwh, heat_kwh, gas_m3"
        " FROM dispatch_slots WHERE plan_code = ? ORDER BY hour, unit_code",
        (header["code"],),
    )
    return _payload(header, slots, [])


def list_plans(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT p.*, a.plan_code IS NOT NULL AS has_actual FROM dispatch_plans p"
        " LEFT JOIN dispatch_actuals a ON a.plan_code = p.code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR p.plan_on >= ?) AND (? IS NULL OR p.plan_on <= ?)"
        " ORDER BY p.plan_on DESC, p.code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
