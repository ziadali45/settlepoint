"""Valorisation batches and dispatches: mass balance and gate value.

A batch is one washed lot: inlet wet tonnes in, washed product and
rejects out, the remainder process loss. Product leaves only
through a dispatch to an outlet whose route and contract criteria
the batch meets; a rejected load is recorded with its haul cost
but consumes neither product nor outlet capacity.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs, valorisation
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def create_batch(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    batch_material: str,
    batch_produced_on: str,
    batch_inlet_wet_tonnes: float,
    batch_washed_product_tonnes: float,
    batch_rejects_tonnes: float,
    batch_moisture_pct: float,
    batch_organic_pct: float,
    batch_contamination_pct: float,
    *,
    batch_grit_unit_code: str | None = None,
) -> Row:
    """Record one washed lot; product plus rejects cannot exceed inlet."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    material = specs.require_choice(batch_material, valorisation.MATERIALS, "material")
    produced = specs.parse_date(batch_produced_on, "produced_on").isoformat()
    inlet = specs.require_positive(batch_inlet_wet_tonnes, "inlet_wet_tonnes")
    product = specs.require_non_negative(batch_washed_product_tonnes, "washed_product_tonnes")
    rejects = specs.require_non_negative(batch_rejects_tonnes, "rejects_tonnes")
    if product + rejects > inlet:
        raise invalid("washed_product_tonnes", "product plus rejects exceeds inlet mass")
    values: Row = {
        "material": material,
        "produced_on": produced,
        "inlet_wet_tonnes": inlet,
        "washed_product_tonnes": product,
        "rejects_tonnes": rejects,
        "moisture_pct": valorisation.require_pct(batch_moisture_pct, "moisture_pct"),
        "organic_pct": valorisation.require_pct(batch_organic_pct, "organic_pct"),
        "contamination_pct": valorisation.require_pct(batch_contamination_pct, "contamination_pct"),
        "status": "stored",
        "grit_unit_code": None,
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if batch_grit_unit_code:
            unit = store.fetch_code("grit_units", "grit unit", batch_grit_unit_code)
            if unit["plant_code"] != plant["code"]:
                raise invalid("grit_unit", "grit unit belongs to another plant")
            values["grit_unit_code"] = unit["code"]
        if store.exists("valorisation_batches", code):
            raise duplicate("valorisation batch", code)
        store.insert_row(
            "valorisation_batches",
            {
                "code": code,
                "plant_code": plant["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "valorisation_batch", code, str(plant["code"]))
    return get_batch(store, code)


def batch_balance(batch: Row, accepted_tonnes: float, diverted_tonnes: float) -> Row:
    """Mass-balance and dispatch fields derived for one batch row."""
    inlet = float(batch["inlet_wet_tonnes"])
    product = float(batch["washed_product_tonnes"])
    rejects = float(batch["rejects_tonnes"])
    return {
        "grade": valorisation.grade_batch(
            str(batch["material"]), float(batch["organic_pct"]), float(batch["contamination_pct"])
        ),
        "process_loss_tonnes": round(inlet - product - rejects, 3),
        "product_yield_pct": ranking.pct(product, inlet),
        "rejects_pct": ranking.pct(rejects, inlet),
        "process_loss_pct": ranking.pct(inlet - product - rejects, inlet),
        "dry_product_tonnes": round(product * (100.0 - float(batch["moisture_pct"])) / 100.0, 3),
        "organic_tonnes": round(product * float(batch["organic_pct"]) / 100.0, 3),
        "dispatched_tonnes": round(accepted_tonnes, 3),
        "remaining_product_tonnes": round(product - accepted_tonnes, 3),
        "diverted_tonnes": round(diverted_tonnes, 3),
        "diversion_of_product_pct": ranking.pct(diverted_tonnes, product),
    }


def get_batch(store: Store, code: str) -> Row:
    batch = store.fetch_code("valorisation_batches", "valorisation batch", code)
    totals = store.query_one_required(
        "SELECT COALESCE(SUM(CASE WHEN d.status = 'accepted' THEN d.wet_tonnes ELSE 0 END), 0)"
        " AS accepted_tonnes,"
        " COALESCE(SUM(CASE WHEN d.status = 'accepted' AND o.route <> 'landfill'"
        " THEN d.wet_tonnes ELSE 0 END), 0) AS diverted_tonnes,"
        " COALESCE(SUM(d.net_cents), 0) AS net_cents, COUNT(d.code) AS dispatches"
        " FROM valorisation_batches b"
        " LEFT JOIN valorisation_dispatches d ON d.batch_code = b.code"
        " LEFT JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " WHERE b.code = ?",
        (batch["code"],),
    )
    return {
        **batch,
        **batch_balance(batch, float(totals["accepted_tonnes"]), float(totals["diverted_tonnes"])),
        "dispatches": int(totals["dispatches"]),
        "net_cents": int(totals["net_cents"]),
        "net_value": specs.format_money(int(totals["net_cents"])),
    }
