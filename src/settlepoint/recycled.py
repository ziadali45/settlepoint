"""Recycled water production and reuse accounting.

Final effluent reused for washdown, polymer make-up and irrigation
offsets potable demand, but only the fraction actually used counts:
production beyond use is discharge by another name. Daily records
split use by purpose and refuse a day whose uses exceed
production, so the reuse rate in the summary is honest.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor


def record_day(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    produced_m3: float,
    *,
    used_process_m3: float = 0.0,
    used_irrigation_m3: float = 0.0,
    used_other_m3: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    produced = specs.require_non_negative(produced_m3, "produced_m3")
    uses = {
        "used_process_m3": specs.require_non_negative(used_process_m3, "used_process_m3"),
        "used_irrigation_m3": specs.require_non_negative(used_irrigation_m3, "used_irrigation_m3"),
        "used_other_m3": specs.require_non_negative(used_other_m3, "used_other_m3"),
    }
    if sum(uses.values()) > produced:
        raise invalid("produced_m3", "recorded uses exceed production for the day")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "recycled_water",
            "recycled water day",
            str(plant["code"]),
            "read_on",
            day,
            {"produced_m3": produced, **uses},
        )
        store.audit(actor, "record", "recycled_water", str(plant["code"]), f"{day} {produced:g} m3")
    return {
        "plant_code": plant["code"],
        "read_on": day,
        "produced_m3": produced,
        **uses,
        "used_total_m3": round(sum(uses.values()), 2),
        "reuse_rate_pct": round(100.0 * sum(uses.values()) / produced, 1) if produced else None,
    }


def list_days(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM recycled_water WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )


def recycled_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Reuse rate against treated flow and potable offset."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    days = list_days(store, str(plant["code"]), start, end)
    produced = sum(float(row["produced_m3"]) for row in days)
    process = sum(float(row["used_process_m3"]) for row in days)
    irrigation = sum(float(row["used_irrigation_m3"]) for row in days)
    other = sum(float(row["used_other_m3"]) for row in days)
    used = process + irrigation + other
    flow = store.query_one_required(
        "SELECT COALESCE(SUM(flow_m3), 0) AS flow_m3 FROM flow_readings"
        " WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    treated = float(flow["flow_m3"])
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "days": len(days),
        "produced_m3": round(produced, 2),
        "used_process_m3": round(process, 2),
        "used_irrigation_m3": round(irrigation, 2),
        "used_other_m3": round(other, 2),
        "used_total_m3": round(used, 2),
        "unused_m3": round(produced - used, 2),
        "reuse_rate_pct": round(100.0 * used / produced, 1) if produced else None,
        "treated_flow_m3": round(treated, 2),
        "reuse_share_of_treated_pct": round(100.0 * used / treated, 2) if treated else None,
        "partial": not days or treated == 0,
    }


def recycled_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly reuse rate with best and worst months named."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(read_on, 1, 7) AS month, COUNT(*) AS days,"
        " SUM(produced_m3) AS produced_m3,"
        " SUM(used_process_m3 + used_irrigation_m3 + used_other_m3) AS used_m3"
        " FROM recycled_water WHERE plant_code = ?"
        " GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "days": int(row["days"]),
            "produced_m3": round(float(row["produced_m3"]), 2),
            "used_m3": round(float(row["used_m3"]), 2),
            "reuse_rate_pct": round(100.0 * float(row["used_m3"]) / float(row["produced_m3"]), 1)
            if float(row["produced_m3"])
            else None,
        }
        for row in rows
    ]
    rated = [month for month in months if month["reuse_rate_pct"] is not None]
    return {
        "plant_code": plant["code"],
        "months": months,
        "best_month": max(rated, key=lambda m: float(m["reuse_rate_pct"]))["month"]
        if rated
        else None,
        "worst_month": min(rated, key=lambda m: float(m["reuse_rate_pct"]))["month"]
        if rated
        else None,
        "partial": not months,
    }


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by reuse rate over a shared period."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        recycled_summary(store, str(plant["code"]), start, end)
        for plant in plants.list_plants(store)
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (
            summary["reuse_rate_pct"] is None,
            -(summary["reuse_rate_pct"] or 0.0),
        ),
    )
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "best_reuse": ranked[0]["plant_code"]
        if ranked and ranked[0]["reuse_rate_pct"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }
