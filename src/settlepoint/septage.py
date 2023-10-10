"""Septage receiving: tanker loads tipped at the inlet works.

Septage is small in volume and large in strength, so a busy
receiving day can shock a works that looked comfortable on flow
alone. Loads are logged by haulier and source with volume,
optional BOD and charge; the summary puts the received load
against the plant's design flow, names the peak day, and prices
the service per cubic metre.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

# Typical septage strength when no sample was taken, stated in output.
DEFAULT_BOD_MG_L = 6000.0


def record_load(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    haulier: str,
    source_kind: str,
    received_on: str,
    volume_m3: float,
    *,
    bod_mg_l: float | None = None,
    charge: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    haulier = specs.require_text(haulier, "haulier")
    source_kind = specs.require_choice(source_kind, specs.SEPTAGE_SOURCES, "source_kind")
    day = specs.parse_date(received_on, "received_on").isoformat()
    volume = specs.require_positive(volume_m3, "volume_m3")
    bod = specs.require_non_negative(bod_mg_l, "bod_mg_l") if bod_mg_l is not None else None
    charge_cents = specs.parse_money_cents(charge, "charge") if charge is not None else 0
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("septage_loads", code):
            raise duplicate("septage load", code)
        store.execute(
            "INSERT INTO septage_loads (code, plant_code, haulier, source_kind,"
            " received_on, volume_m3, bod_mg_l, charge_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                haulier,
                source_kind,
                day,
                volume,
                bod,
                charge_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "receive", "septage", code, f"{volume:g} m3 from {haulier}")
    return get_load(store, code)


def get_load(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("septage_loads", "septage load", code)


def list_loads(
    store: Store,
    plant_code: str | None = None,
    haulier: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM septage_loads WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR haulier = ?)"
        " AND (? IS NULL OR received_on >= ?) AND (? IS NULL OR received_on <= ?)"
        " ORDER BY received_on DESC, code",
        (plant, plant, haulier, haulier, *specs.optional_date_range(since, until)),
    )


def septage_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Received volume, BOD load, revenue and the peak day."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    loads = list_loads(store, str(plant["code"]), None, start, end)
    volume = sum(float(load["volume_m3"]) for load in loads)
    bod_kg = sum(
        float(load["volume_m3"])
        * (float(load["bod_mg_l"]) if load["bod_mg_l"] is not None else DEFAULT_BOD_MG_L)
        / 1000.0
        for load in loads
    )
    sampled = sum(1 for load in loads if load["bod_mg_l"] is not None)
    charge_cents = sum(int(load["charge_cents"]) for load in loads)
    by_day: dict[str, float] = {}
    for load in loads:
        by_day[str(load["received_on"])] = by_day.get(str(load["received_on"]), 0.0) + float(
            load["volume_m3"]
        )
    peak_day = max(by_day.items(), key=lambda item: item[1]) if by_day else None
    by_source = []
    for source in specs.SEPTAGE_SOURCES:
        items = [load for load in loads if load["source_kind"] == source]
        if items:
            source_volume = sum(float(load["volume_m3"]) for load in items)
            by_source.append(
                {
                    "source_kind": source,
                    "loads": len(items),
                    "volume_m3": round(source_volume, 2),
                    "share_pct": round(100.0 * source_volume / volume, 1) if volume else None,
                }
            )
    design_flow = float(plant["design_flow_m3d"])
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "loads": len(loads),
        "volume_m3": round(volume, 2),
        "bod_kg": round(bod_kg, 1),
        "bod_sampled_loads": sampled,
        "default_bod_mg_l": DEFAULT_BOD_MG_L,
        "revenue": specs.format_money(charge_cents),
        "revenue_per_m3": specs.format_money(round(charge_cents / volume)) if volume else None,
        "peak_day": peak_day[0] if peak_day else None,
        "peak_day_volume_m3": round(peak_day[1], 2) if peak_day else None,
        "peak_day_design_flow_pct": round(100.0 * peak_day[1] / design_flow, 2)
        if peak_day and design_flow
        else None,
        "by_source": by_source,
        "partial": not loads,
    }
