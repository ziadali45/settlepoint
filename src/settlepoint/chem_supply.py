"""Chemical supply resilience: suppliers, contracts, deliveries.

Catalogue, stock and dosing movements stay in ``chemicals``;
stock-cover and shortage risk live in ``chem_supply_risk`` and
read consumption from the movement ledger, not a copy of it.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
SUPPLIER_STATUSES = ("active", "suspended", "retired")
CONTRACT_ROLES = ("primary", "alternate")
CONTRACT_STATUSES = ("active", "suspended", "expired", "terminated")
DELIVERY_STATUSES = ("pending", "delivered", "partial", "rejected")
SUPPLIER_TRANSITIONS = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
CONTRACT_TRANSITIONS = {
    "active": ("suspended", "expired", "terminated"),
    "suspended": ("active", "expired", "terminated"),
    "expired": (),
    "terminated": (),
}
SUPPLIER_REGISTRY = entities.Registry("chem_suppliers", "chemical supplier", "chem_supplier")
CONTRACT_REGISTRY = entities.Registry(
    "chem_supply_contracts", "chemical supply contract", "chem_contract"
)


def create_supplier(
    store: Store,
    actor: str | None,
    code: str,
    supplier_name: str,
    lead_time_days: float,
    *,
    contact: str = "",
) -> Row:
    """Register a chemical supplier with its standard lead time."""
    return entities.create_entity(
        store,
        require_actor(actor),
        SUPPLIER_REGISTRY,
        specs.require_code(code),
        {
            "name": specs.require_text(supplier_name, "name"),
            "status": "active",
            "lead_time_days": specs.require_positive(lead_time_days, "lead_time_days"),
            "contact": specs.optional_text(contact, "contact"),
        },
        get_supplier,
        audit_detail=specs.require_text(supplier_name, "name"),
    )


def get_supplier(store: Store, code: str) -> Row:
    supplier = store.fetch_code("chem_suppliers", "chemical supplier", code)
    counts = store.query_one_required(
        "SELECT COUNT(*) AS contracts,"
        " COALESCE(SUM(status = 'active'), 0) AS active_contracts"
        " FROM chem_supply_contracts WHERE supplier_code = ?",
        (supplier["code"],),
    )
    return {**supplier, **{key: int(value) for key, value in counts.items()}}


def list_suppliers(store: Store, status: str | None = None) -> list[Row]:
    checked = specs.optional_choice(status, SUPPLIER_STATUSES, "status")
    rows = store.query_all(
        "SELECT s.*, COUNT(c.code) AS contracts,"
        " COALESCE(SUM(c.status = 'active'), 0) AS active_contracts"
        " FROM chem_suppliers s LEFT JOIN chem_supply_contracts c"
        " ON c.supplier_code = s.code WHERE (? IS NULL OR s.status = ?)"
        " GROUP BY s.code ORDER BY s.code",
        (checked, checked),
    )
    return [
        {
            **row,
            "contracts": int(row["contracts"]),
            "active_contracts": int(row["active_contracts"]),
        }
        for row in rows
    ]


set_supplier_status = entities.status_setter(
    SUPPLIER_REGISTRY, SUPPLIER_TRANSITIONS, SUPPLIER_STATUSES, get_supplier
)
