"""Chemical delivery acceptance against concentration specification.

Dosing calculations assume the delivered strength on the label. A
weak load quietly under-doses until the process complains, so each
delivery is checked against its specification band before
acceptance; out-of-spec loads are recorded as rejected and never
reach stock, and the summary prices supplier reliability by
rejection rate and strength drift.
"""

from __future__ import annotations

from typing import Any

from settlepoint import chemicals, plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor


def record_delivery(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    chemical_code: str,
    supplier: str,
    delivered_on: str,
    quantity: float,
    concentration_pct: float,
    spec_min_pct: float,
    spec_max_pct: float,
    *,
    receive_into_stock: bool = True,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    supplier = specs.require_text(supplier, "supplier")
    day = specs.parse_date(delivered_on, "delivered_on").isoformat()
    quantity = specs.require_positive(quantity, "quantity")
    for value, field in (
        (concentration_pct, "concentration_pct"),
        (spec_min_pct, "spec_min_pct"),
        (spec_max_pct, "spec_max_pct"),
    ):
        if not 0 <= value <= 100:
            raise invalid(field, "must be between 0 and 100")
    if spec_max_pct < spec_min_pct:
        raise invalid("spec_max_pct", "must not be below spec_min_pct")
    accepted = spec_min_pct <= concentration_pct <= spec_max_pct
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        chemical = chemicals.get_chemical(store, chemical_code)
        if store.exists("chemical_deliveries", code):
            raise duplicate("chemical delivery", code)
        store.execute(
            "INSERT INTO chemical_deliveries (code, plant_code, chemical_code,"
            " supplier, delivered_on, quantity, concentration_pct, spec_min_pct,"
            " spec_max_pct, accepted, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                chemical["code"],
                supplier,
                day,
                quantity,
                concentration_pct,
                spec_min_pct,
                spec_max_pct,
                int(accepted),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        if accepted and receive_into_stock:
            chemicals.receive_stock(
                store,
                actor,
                str(plant["code"]),
                str(chemical["code"]),
                quantity,
                note=f"delivery {code}",
            )
        store.audit(
            actor,
            "accept" if accepted else "reject",
            "chemical_delivery",
            code,
            f"{concentration_pct:g}% vs {spec_min_pct:g}-{spec_max_pct:g}%",
        )
    return get_delivery(store, code)


def get_delivery(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("chemical_deliveries", "chemical delivery", code)


def list_deliveries(
    store: Store,
    chemical_code: str | None = None,
    supplier: str | None = None,
    *,
    rejected_only: bool = False,
) -> list[dict[str, Any]]:
    chemical = specs.optional_code(chemical_code, "chemical")
    return store.query_all(
        "SELECT * FROM chemical_deliveries WHERE (? IS NULL OR chemical_code = ?)"
        " AND (? IS NULL OR supplier = ?) AND (? = 0 OR accepted = 0)"
        " ORDER BY delivered_on DESC, code",
        (chemical, chemical, supplier, supplier, int(rejected_only)),
    )
