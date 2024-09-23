"""Valorisation batches and dispatches: mass balance and gate value.

A batch is one washed lot: inlet wet tonnes in, washed product and
rejects out, the remainder process loss. Product leaves only
through a dispatch to an outlet whose route and contract criteria
the batch meets; a rejected load is recorded with its haul cost
but consumes neither product nor outlet capacity.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, plants, ranking, specs, valorisation
from settlepoint.errors import conflict, duplicate, invalid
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


def list_batches(
    store: Store,
    plant_code: str | None = None,
    material: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    checked_material = specs.optional_choice(material, valorisation.MATERIALS, "material")
    checked_status = specs.optional_choice(status, valorisation.BATCH_STATUSES, "status")
    rows = store.query_all(
        "SELECT code FROM valorisation_batches"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR material = ?)"
        " AND (? IS NULL OR status = ?)"
        " AND (? IS NULL OR produced_on >= ?) AND (? IS NULL OR produced_on <= ?)"
        " ORDER BY produced_on DESC, code",
        (
            plant,
            plant,
            checked_material,
            checked_material,
            checked_status,
            checked_status,
            *specs.optional_date_range(since, until),
        ),
    )
    return [get_batch(store, str(row["code"])) for row in rows]


def set_batch_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    return entities.set_status(
        store,
        require_actor(actor),
        valorisation.BATCH_REGISTRY,
        valorisation.BATCH_TRANSITIONS,
        valorisation.BATCH_STATUSES,
        get_batch,
        code,
        status,
    )


def _dispatch_row(row: Row) -> Row:
    return {
        **row,
        "revenue": specs.format_money(int(row["revenue_cents"])),
        "avoided_landfill": specs.format_money(int(row["avoided_landfill_cents"])),
        "gate_fee": specs.format_money(int(row["gate_fee_cents"])),
        "haul_cost": specs.format_money(int(row["haul_cost_cents"])),
        "net_value": specs.format_money(int(row["net_cents"])),
        "net_per_tonne": specs.format_money(
            round(int(row["net_cents"]) / float(row["wet_tonnes"]))
        ),
        "diverted": row["route"] != "landfill" and row["status"] == "accepted",
    }


def record_dispatch(
    store: Store,
    actor: str | None,
    code: str,
    batch_code: str,
    outlet_code: str,
    dispatched_on: str,
    dispatch_wet_tonnes: float,
    *,
    dispatch_outcome: str = "accepted",
) -> Row:
    """Dispatch product to an outlet; accepted loads must meet every
    criterion and fit capacity, rejected loads record haul only."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(dispatched_on, "dispatched_on").isoformat()
    tonnes = specs.require_positive(dispatch_wet_tonnes, "wet_tonnes")
    outcome = specs.require_choice(dispatch_outcome, valorisation.DISPATCH_STATUSES, "outcome")
    with store.transaction():
        batch = store.fetch_code("valorisation_batches", "valorisation batch", batch_code)
        outlet = store.fetch_code("valorisation_outlets", "valorisation outlet", outlet_code)
        if store.exists("valorisation_dispatches", code):
            raise duplicate("valorisation dispatch", code)
        if day < str(batch["produced_on"]):
            raise invalid("dispatched_on", "must not precede the batch production date")
        if outlet["contract_start"] and day < str(outlet["contract_start"]):
            raise conflict("dispatch date precedes the outlet contract")
        if outlet["contract_end"] and day > str(outlet["contract_end"]):
            raise conflict("dispatch date is after the outlet contract")
        problems = valorisation.route_problems(batch, outlet)
        blocking = [
            p for p in problems if p in ("plant_mismatch", "outlet_not_active", "batch_not_stored")
        ]
        if blocking:
            raise conflict(f"dispatch refused: {', '.join(blocking)}")
        if outcome == "accepted" and problems:
            raise conflict(f"batch does not meet acceptance criteria: {', '.join(problems)}")
        if outcome == "accepted":
            used = store.query_one_required(
                "SELECT COALESCE(SUM(wet_tonnes), 0) AS tonnes FROM valorisation_dispatches"
                " WHERE batch_code = ? AND status = 'accepted'",
                (batch["code"],),
            )
            if float(used["tonnes"]) + tonnes > float(batch["washed_product_tonnes"]):
                raise conflict("dispatch exceeds the batch remaining product")
            month_used = store.query_one_required(
                "SELECT COALESCE(SUM(wet_tonnes), 0) AS tonnes FROM valorisation_dispatches"
                " WHERE outlet_code = ? AND status = 'accepted'"
                " AND substr(dispatched_on, 1, 7) = substr(?, 1, 7)",
                (outlet["code"], day),
            )
            if float(month_used["tonnes"]) + tonnes > float(outlet["monthly_capacity_tonnes"]):
                raise conflict("dispatch exceeds the outlet monthly capacity")
        accepted = outcome == "accepted"
        revenue = round(tonnes * int(outlet["revenue_cents_per_tonne"])) if accepted else 0
        avoided = (
            round(tonnes * int(outlet["avoided_landfill_cents_per_tonne"]))
            if accepted and outlet["route"] != "landfill"
            else 0
        )
        gate = round(tonnes * int(outlet["gate_fee_cents_per_tonne"])) if accepted else 0
        haul = round(tonnes * float(outlet["distance_km"]) * int(outlet["haul_cents_per_tonne_km"]))
        store.insert_row(
            "valorisation_dispatches",
            {
                "code": code,
                "batch_code": batch["code"],
                "outlet_code": outlet["code"],
                "dispatched_on": day,
                "wet_tonnes": tonnes,
                "revenue_cents": revenue,
                "avoided_landfill_cents": avoided,
                "gate_fee_cents": gate,
                "haul_cost_cents": haul,
                "net_cents": revenue + avoided - gate - haul,
                "status": outcome,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "dispatch", "valorisation_batch", str(batch["code"]), code)
    row = store.query_one_required(
        "SELECT d.*, o.route, o.plant_code, b.material FROM valorisation_dispatches d"
        " JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " JOIN valorisation_batches b ON b.code = d.batch_code WHERE d.code = ?",
        (code,),
    )
    return {**_dispatch_row(row), "problems": problems}
