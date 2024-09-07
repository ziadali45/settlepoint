"""Standby fuel reporting: reorder, reconciliation and resilience.

The watchlist is the summary's per-tank problem flags sorted by
how many problems a tank carries, so the tank that is low,
stale and untested surfaces above one that is merely low.
Delivery reconciliation totals book against dipped over a
period; a supplier consistently short shows up there even when
each single delivery stays inside the two-percent tolerance.
"""

from __future__ import annotations

from typing import Any

from settlepoint import fuel, fuel_resilience, plants, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]


def fuel_reorder(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Tanks at or below reorder, or unmeasured, with order sizing."""
    entries = []
    for entry in fuel_resilience.tank_entries(store, plant_code, as_of):
        level = entry["level_litres"]
        if level is not None and float(level) > float(entry["reorder_litres"]):
            continue
        capacity = float(entry["capacity_litres"])
        fill = round(capacity - float(level), 2) if level is not None else None
        daily = float(entry["consumption_90d_litres"]) / 90.0
        if level is None:
            state = "unknown"
        elif float(level) <= float(entry["reserve_litres"]):
            state = "below_reserve"
        else:
            state = "below_reorder"
        entries.append(
            {
                **entry,
                "state": state,
                "fill_to_capacity_litres": fill,
                "order_cost_cents": (
                    round(fill * int(entry["unit_cost_cents_per_litre"]))
                    if fill is not None
                    else None
                ),
                "days_of_cover": round(float(level) / daily, 2) if level and daily else None,
            }
        )
    return {
        "as_of": specs.as_of_day(as_of).isoformat(),
        "plant_code": specs.optional_code(plant_code, "plant"),
        "reorder": entries,
        "partial": any(e["level_litres"] is None for e in entries),
    }


def fuel_reconciliation(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> Row:
    """Book-versus-dipped totals over a delivery period."""
    plant = specs.optional_code(plant_code, "plant")
    deliveries = [
        d
        for d in fuel.list_deliveries(store, None, since, until)
        if plant is None or d["plant_code"] == plant
    ]
    invoiced = ranking.total(deliveries, "invoiced_litres")
    dipped = ranking.total(deliveries, "dipped_gain_litres")
    return {
        "plant_code": plant,
        "deliveries": len(deliveries),
        "invoiced_litres": invoiced,
        "dipped_gain_litres": dipped,
        "variance_litres": round(dipped - invoiced, 2),
        "variance_pct": ranking.pct(dipped - invoiced, invoiced, 2),
        "cost_cents": sum(int(d["cost_cents"]) for d in deliveries),
        "flagged": [d["code"] for d in deliveries if not d["reconciled"]],
        "partial": not deliveries,
    }


def fuel_summary(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Tank fleet, stored fuel and resilience problems at a glance."""
    tanks = fuel.list_tanks(store, plant_code)
    entries = fuel_resilience.tank_entries(store, plant_code, as_of)
    levels = ranking.optional_values(entries, "level_litres")
    autonomies = ranking.optional_values(entries, "autonomy_hours_at_75pct")
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "as_of": specs.as_of_day(as_of).isoformat(),
        "tanks": len(tanks),
        "in_service_tanks": len(entries),
        "total_capacity_litres": ranking.total(tanks, "capacity_litres"),
        "stored_litres": round(sum(levels), 2),
        "measured_tanks": len(levels),
        "below_reserve": [e["tank_code"] for e in entries if "below_reserve" in e["problems"]],
        "below_reorder": [e["tank_code"] for e in entries if "below_reorder" in e["problems"]],
        "stale_fuel": [e["tank_code"] for e in entries if e["stale_fuel"]],
        "quality_problems": [
            e["tank_code"]
            for e in entries
            if {"quality_never_tested", "quality_failed", "quality_overdue"} & set(e["problems"])
        ],
        "mean_autonomy_hours_at_75pct": ranking.mean(autonomies, 2),
        "min_autonomy_hours_at_75pct": min(autonomies) if autonomies else None,
        "tanks_with_problems": sum(1 for e in entries if e["problems"]),
        "partial": not tanks or len(levels) < len(entries),
    }


def fuel_watchlist(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """In-service tanks with problems, worst first."""
    entries = [e for e in fuel_resilience.tank_entries(store, plant_code, as_of) if e["problems"]]
    entries.sort(key=lambda e: (-len(e["problems"]), str(e["tank_code"])))
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "as_of": specs.as_of_day(as_of).isoformat(),
        "watchlist": entries,
        "partial": any(e["level_litres"] is None for e in entries),
    }


def fuel_trend(store: Store, plant_code: str | None = None) -> Row:
    """Monthly deliveries, consumption and delivery cost."""
    plant = specs.optional_code(plant_code, "plant")
    deliveries = [
        d for d in fuel.list_deliveries(store) if plant is None or d["plant_code"] == plant
    ]
    consumption = [
        c
        for c in fuel_resilience.list_consumption(store)
        if plant is None or c["plant_code"] == plant
    ]
    months = sorted(
        {str(d["delivered_on"])[:7] for d in deliveries}
        | {str(c["consumed_on"])[:7] for c in consumption}
    )
    entries = []
    for month in months:
        own_deliveries = [d for d in deliveries if str(d["delivered_on"])[:7] == month]
        own_consumption = [c for c in consumption if str(c["consumed_on"])[:7] == month]
        entries.append(
            {
                "month": month,
                "deliveries": len(own_deliveries),
                "delivered_litres": ranking.total(own_deliveries, "dipped_gain_litres"),
                "delivery_cost_cents": sum(int(d["cost_cents"]) for d in own_deliveries),
                "consumption_litres": ranking.total(own_consumption, "litres"),
                "run_hours": ranking.total(own_consumption, "run_hours"),
            }
        )
    return {"plant_code": plant, "months": entries, "partial": not entries}


def fuel_compare(store: Store, as_of: str | None = None) -> Row:
    """Rank plants by mean tank autonomy at 75% load."""
    entries = []
    for plant in plants.list_plants(store):
        summary = fuel_summary(store, str(plant["code"]), as_of)
        entries.append(
            {
                "plant_code": plant["code"],
                "tanks": summary["tanks"],
                "in_service_tanks": summary["in_service_tanks"],
                "stored_litres": summary["stored_litres"],
                "mean_autonomy_hours_at_75pct": summary["mean_autonomy_hours_at_75pct"],
                "min_autonomy_hours_at_75pct": summary["min_autonomy_hours_at_75pct"],
                "tanks_with_problems": summary["tanks_with_problems"],
                "partial": summary["partial"],
            }
        )
    entries.sort(
        key=lambda e: (
            e["mean_autonomy_hours_at_75pct"] is None,
            -float(e["mean_autonomy_hours_at_75pct"] or 0.0),
            str(e["plant_code"]),
        )
    )
    best = (
        entries[0]["plant_code"]
        if entries and entries[0]["mean_autonomy_hours_at_75pct"] is not None
        else None
    )
    return {
        "as_of": specs.as_of_day(as_of).isoformat(),
        "plants": entries,
        "best_plant": best,
        "partial": not entries or any(e["partial"] for e in entries),
    }
