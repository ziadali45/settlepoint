"""Sludge dewatering performance: capture, cake solids, polymer.

A press or centrifuge is judged on three numbers that pull against
each other: solids capture (feed dry tonnes that leave in cake,
not in filtrate back to the works), cake solids (water still
being hauled away), and polymer dose per dry tonne. Recording
all three daily makes the trade-off visible: pushing cake solids
up with polymer while capture falls is not an improvement, and
the summary names days below the capture floor or above the
polymer ceiling instead of averaging them away.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entity_readings, plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

CAPTURE_FLOOR_PCT = 90.0
POLYMER_CEILING_KG_PER_TDS = 12.0
CAKE_SOLIDS_FLOOR_PCT = 18.0


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    feed = float(row["feed_dry_tonnes"])
    cake = float(row["cake_dry_tonnes"])
    capture = 100.0 * cake / feed
    polymer_rate = float(row["polymer_kg"]) / feed
    wet_cake = cake / (float(row["cake_solids_pct"]) / 100.0)
    problems = []
    if capture < CAPTURE_FLOOR_PCT:
        problems.append("capture_below_floor")
    if polymer_rate > POLYMER_CEILING_KG_PER_TDS:
        problems.append("polymer_above_ceiling")
    if float(row["cake_solids_pct"]) < CAKE_SOLIDS_FLOOR_PCT:
        problems.append("cake_solids_low")
    return {
        "capture_pct": round(capture, 1),
        "polymer_kg_per_tds": round(polymer_rate, 2),
        "wet_cake_tonnes": round(wet_cake, 2),
        "throughput_tds_per_hour": round(feed / float(row["run_hours"]), 3),
        "solids_returned_tonnes": round(feed - cake, 3),
        **entity_readings.verdict_fields(problems, "performing"),
    }


def record_run(
    store: Store,
    actor: str | None,
    plant_code: str,
    reading_date: str,
    feed_dry_tonnes: float,
    cake_dry_tonnes: float,
    cake_solids_pct: float,
    run_hours: float,
    *,
    polymer_kg: float = 0.0,
    filtrate_solids_mg_l: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(reading_date, "read_on").isoformat()
    feed = specs.require_positive(feed_dry_tonnes, "feed_dry_tonnes")
    cake = specs.require_non_negative(cake_dry_tonnes, "cake_dry_tonnes")
    if cake > feed:
        raise invalid("cake_dry_tonnes", "cake dry solids cannot exceed feed dry solids")
    solids = specs.require_positive(cake_solids_pct, "cake_solids_pct")
    if solids > 100.0:
        raise invalid("cake_solids_pct", "must be between 0 and 100")
    hours = specs.require_positive(run_hours, "run_hours")
    if hours > 24.0:
        raise invalid("run_hours", "a day has at most 24 run hours")
    polymer = specs.require_non_negative(polymer_kg, "polymer_kg")
    filtrate = (
        None
        if filtrate_solids_mg_l is None
        else specs.require_non_negative(filtrate_solids_mg_l, "filtrate_solids_mg_l")
    )
    values: dict[str, Any] = {
        "feed_dry_tonnes": feed,
        "cake_dry_tonnes": cake,
        "cake_solids_pct": solids,
        "polymer_kg": polymer,
        "run_hours": hours,
        "filtrate_solids_mg_l": filtrate,
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "dewatering_runs", "dewatering run", str(plant["code"]), "read_on", day, values
        )
        store.audit(actor, "record", "dewatering", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_runs(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    return ranking.list_daily_verdicts(store, "dewatering_runs", _verdict, plant_code, since, until)


def dewatering_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Capture, cake solids and polymer over a period, weighted."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]), since, until)
    feed = ranking.total(days, "feed_dry_tonnes", 6)
    cake = ranking.total(days, "cake_dry_tonnes", 6)
    polymer = ranking.total(days, "polymer_kg", 6)
    wet = ranking.total(days, "wet_cake_tonnes", 6)
    return {
        "plant_code": plant["code"],
        "days": len(days),
        "feed_dry_tonnes": round(feed, 2),
        "cake_dry_tonnes": round(cake, 2),
        "wet_cake_tonnes": round(wet, 2),
        "capture_pct": ranking.pct(cake, feed),
        "cake_solids_pct": ranking.pct(cake, wet),
        "polymer_kg": round(polymer, 1),
        "polymer_kg_per_tds": round(polymer / feed, 2) if feed else None,
        "performing_days": sum(1 for day in days if day["performing"]),
        "capture_shortfall_days": ranking.problem_days(days, "capture_below_floor"),
        "polymer_excess_days": ranking.problem_days(days, "polymer_above_ceiling"),
        "partial": not days,
    }


def dewatering_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly capture and polymer rate, feed-weighted."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]))
    entries = []
    for month, rows in ranking.monthly_groups(days):
        feed = ranking.total(rows, "feed_dry_tonnes", 6)
        entries.append(
            {
                "month": month,
                "days": len(rows),
                "capture_pct": ranking.pct(ranking.total(rows, "cake_dry_tonnes", 6), feed),
                "polymer_kg_per_tds": round(ranking.total(rows, "polymer_kg", 6) / feed, 2)
                if feed
                else None,
                "wet_cake_tonnes": ranking.total(rows, "wet_cake_tonnes"),
            }
        )
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by solids capture over a shared period."""
    return ranking.compare_plants(
        store, since, until, dewatering_summary, "capture_pct", "best_capture"
    )
