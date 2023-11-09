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


def delivery_summary(
    store: Store,
    chemical_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Rejection rate and strength drift by supplier."""
    chemical = specs.optional_code(chemical_code, "chemical")
    rows = store.query_all(
        "SELECT * FROM chemical_deliveries WHERE (? IS NULL OR chemical_code = ?)"
        " AND (? IS NULL OR delivered_on >= ?) AND (? IS NULL OR delivered_on <= ?)"
        " ORDER BY delivered_on, code",
        (chemical, chemical, *specs.optional_date_range(since, until)),
    )
    by_supplier: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_supplier.setdefault(str(row["supplier"]), []).append(row)
    suppliers = []
    for supplier, items in sorted(by_supplier.items()):
        rejected = [item for item in items if not item["accepted"]]
        deviations = [
            float(item["concentration_pct"])
            - (float(item["spec_min_pct"]) + float(item["spec_max_pct"])) / 2.0
            for item in items
        ]
        suppliers.append(
            {
                "supplier": supplier,
                "deliveries": len(items),
                "rejected": len(rejected),
                "rejection_rate_pct": round(100.0 * len(rejected) / len(items), 1),
                "accepted_quantity": round(
                    sum(float(item["quantity"]) for item in items if item["accepted"]), 2
                ),
                "mean_deviation_from_spec_midpoint_pct": round(
                    sum(deviations) / len(deviations), 2
                ),
            }
        )
    rejected_all = [row for row in rows if not row["accepted"]]
    return {
        "chemical_code": chemical,
        "since": since,
        "until": until,
        "deliveries": len(rows),
        "rejected": len(rejected_all),
        "rejection_rate_pct": round(100.0 * len(rejected_all) / len(rows), 1) if rows else None,
        "by_supplier": suppliers,
        "rejected_deliveries": rejected_all,
        "partial": not rows,
    }
