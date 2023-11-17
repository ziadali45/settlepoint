"""Screenings, grit and scum removal with disposal cost.

What the inlet works pulls out has to leave again, and its mass
per megalitre treated is a quiet health signal: a rising grit
rate can mean a failing grit trap or a catchment washing in, and
unwashed screenings cost more to dispose of and smell worse.
Loads are logged by kind with washing and destination so the
summary can price each stream and flag unwashed disposal.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor


def record_load(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    kind: str,
    removed_on: str,
    wet_tonnes: float,
    *,
    washed: bool = False,
    destination: str = "",
    cost: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.SCREENINGS_KINDS, "kind")
    day = specs.parse_date(removed_on, "removed_on").isoformat()
    tonnes = specs.require_positive(wet_tonnes, "wet_tonnes")
    cost_cents = specs.parse_money_cents(cost, "cost") if cost is not None else 0
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("screenings_loads", code):
            raise duplicate("screenings load", code)
        store.execute(
            "INSERT INTO screenings_loads (code, plant_code, kind, removed_on,"
            " wet_tonnes, washed, destination, cost_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                kind,
                day,
                tonnes,
                int(washed),
                destination.strip(),
                cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "screenings", code, f"{kind} {tonnes:g} t")
    return get_load(store, code)


def get_load(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("screenings_loads", "screenings load", code)


def list_loads(
    store: Store,
    plant_code: str | None = None,
    kind: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.optional_choice(kind, specs.SCREENINGS_KINDS, "kind")
    return store.query_all(
        "SELECT * FROM screenings_loads WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR kind = ?)"
        " AND (? IS NULL OR removed_on >= ?) AND (? IS NULL OR removed_on <= ?)"
        " ORDER BY removed_on DESC, code",
        (plant, plant, checked, checked, *specs.optional_date_range(since, until)),
    )


def screenings_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Mass per megalitre treated, cost per tonne, unwashed share."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    loads = list_loads(store, str(plant["code"]), None, start, end)
    flow = store.query_one_required(
        "SELECT COALESCE(SUM(flow_m3), 0) AS flow_m3, COUNT(*) AS days"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    treated_ml = float(flow["flow_m3"]) / 1000.0
    by_kind = []
    for kind in specs.SCREENINGS_KINDS:
        items = [load for load in loads if load["kind"] == kind]
        if not items:
            continue
        tonnes = sum(float(load["wet_tonnes"]) for load in items)
        cost_cents = sum(int(load["cost_cents"]) for load in items)
        unwashed = sum(float(load["wet_tonnes"]) for load in items if not load["washed"])
        by_kind.append(
            {
                "kind": kind,
                "loads": len(items),
                "wet_tonnes": round(tonnes, 3),
                "kg_per_megalitre": round(tonnes * 1000.0 / treated_ml, 3) if treated_ml else None,
                "unwashed_tonnes": round(unwashed, 3),
                "unwashed_share_pct": round(100.0 * unwashed / tonnes, 1) if tonnes else None,
                "cost": specs.format_money(cost_cents),
                "cost_per_tonne": specs.format_money(round(cost_cents / tonnes))
                if tonnes
                else None,
            }
        )
    total_tonnes = sum(float(load["wet_tonnes"]) for load in loads)
    total_cost = sum(int(load["cost_cents"]) for load in loads)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "loads": len(loads),
        "total_wet_tonnes": round(total_tonnes, 3),
        "treated_megalitres": round(treated_ml, 3),
        "flow_days": int(flow["days"]),
        "kg_per_megalitre": round(total_tonnes * 1000.0 / treated_ml, 3) if treated_ml else None,
        "total_cost": specs.format_money(total_cost),
        "by_kind": by_kind,
        "partial": not loads or treated_ml == 0,
    }


def screenings_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly screenings mass with the heaviest month named."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(removed_on, 1, 7) AS month, kind, COUNT(*) AS loads,"
        " SUM(wet_tonnes) AS wet_tonnes, SUM(cost_cents) AS cost_cents"
        " FROM screenings_loads WHERE plant_code = ?"
        " GROUP BY month, kind ORDER BY month, kind",
        (plant["code"],),
    )
    months: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = months.setdefault(
            str(row["month"]),
            {"month": row["month"], "loads": 0, "wet_tonnes": 0.0, "cost_cents": 0, "by_kind": {}},
        )
        entry["loads"] += int(row["loads"])
        entry["wet_tonnes"] += float(row["wet_tonnes"])
        entry["cost_cents"] += int(row["cost_cents"])
        entry["by_kind"][row["kind"]] = round(float(row["wet_tonnes"]), 3)
    monthly = [
        {
            "month": entry["month"],
            "loads": entry["loads"],
            "wet_tonnes": round(float(entry["wet_tonnes"]), 3),
            "cost": specs.format_money(int(entry["cost_cents"])),
            "by_kind": entry["by_kind"],
        }
        for entry in months.values()
    ]
    heaviest = max(monthly, key=lambda month: float(month["wet_tonnes"]), default=None)
    return {
        "plant_code": plant["code"],
        "months": monthly,
        "heaviest_month": heaviest["month"] if heaviest else None,
        "partial": not monthly,
    }
