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

from settlepoint import plants, specs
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
        "problems": problems,
        "performing": not problems,
    }


def record_run(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    feed_dry_tonnes: float,
    cake_dry_tonnes: float,
    cake_solids_pct: float,
    run_hours: float,
    *,
    polymer_kg: float = 0.0,
    filtrate_solids_mg_l: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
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
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT * FROM dewatering_runs WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(row)} for row in rows]


def dewatering_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Capture, cake solids and polymer over a period, weighted."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]), since, until)
    feed = sum(float(day["feed_dry_tonnes"]) for day in days)
    cake = sum(float(day["cake_dry_tonnes"]) for day in days)
    polymer = sum(float(day["polymer_kg"]) for day in days)
    wet = sum(float(day["wet_cake_tonnes"]) for day in days)
    return {
        "plant_code": plant["code"],
        "days": len(days),
        "feed_dry_tonnes": round(feed, 2),
        "cake_dry_tonnes": round(cake, 2),
        "wet_cake_tonnes": round(wet, 2),
        "capture_pct": round(100.0 * cake / feed, 1) if feed else None,
        "cake_solids_pct": round(100.0 * cake / wet, 1) if wet else None,
        "polymer_kg": round(polymer, 1),
        "polymer_kg_per_tds": round(polymer / feed, 2) if feed else None,
        "performing_days": sum(1 for day in days if day["performing"]),
        "capture_shortfall_days": [
            day["read_on"] for day in days if "capture_below_floor" in day["problems"]
        ],
        "polymer_excess_days": [
            day["read_on"] for day in days if "polymer_above_ceiling" in day["problems"]
        ],
        "partial": not days,
    }


def dewatering_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly capture and polymer rate, feed-weighted."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]))
    months: dict[str, list[dict[str, Any]]] = {}
    for day in days:
        months.setdefault(str(day["read_on"])[:7], []).append(day)
    entries = []
    for month, rows in sorted(months.items()):
        feed = sum(float(row["feed_dry_tonnes"]) for row in rows)
        cake = sum(float(row["cake_dry_tonnes"]) for row in rows)
        entries.append(
            {
                "month": month,
                "days": len(rows),
                "capture_pct": round(100.0 * cake / feed, 1) if feed else None,
                "polymer_kg_per_tds": round(sum(float(row["polymer_kg"]) for row in rows) / feed, 2)
                if feed
                else None,
                "wet_cake_tonnes": round(sum(float(row["wet_cake_tonnes"]) for row in rows), 2),
            }
        )
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by solids capture over a shared period."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        dewatering_summary(store, str(plant["code"]), start, end)
        for plant in plants.list_plants(store)
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (summary["capture_pct"] is None, -(summary["capture_pct"] or 0.0)),
    )
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "best_capture": ranked[0]["plant_code"]
        if ranked and ranked[0]["capture_pct"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }
