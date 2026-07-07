"""Chemical supply resilience: suppliers, contracts, deliveries.

Catalogue, stock and dosing movements stay in ``chemicals``;
stock cover and reorder points live in ``chem_supply_risk``,
dual-sourcing and shortage risk in ``chem_supply_shortage``,
reading consumption from the movement ledger, not a copy of it.
"""

from __future__ import annotations

from typing import Any

from settlepoint import chemicals, entities, plants, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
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


def create_contract(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    chemical_code: str,
    supplier_code: str,
    contract_role: str,
    unit_price: str,
    starts_on: str,
    *,
    ends_on: str | None = None,
    min_order_qty: float = 0.0,
    lead_time_days: float | None = None,
) -> Row:
    """Contract one supplier for one chemical at one plant."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    role = specs.require_choice(contract_role, CONTRACT_ROLES, "role")
    price_cents = specs.parse_money_cents(unit_price, "unit_price")
    start = specs.parse_date(starts_on, "starts_on").isoformat()
    end = specs.parse_date(ends_on, "ends_on").isoformat() if ends_on else None
    if end is not None and end < start:
        raise invalid("ends_on", "must not precede starts_on")
    lead = None
    if lead_time_days is not None:
        lead = specs.require_positive(lead_time_days, "lead_time_days")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        chemical = chemicals.get_chemical(store, chemical_code)
        supplier = get_supplier(store, supplier_code)
        if supplier["status"] != "active":
            raise conflict(f"supplier {supplier['code']} is {supplier['status']}")
        if store.exists("chem_supply_contracts", code):
            raise duplicate("chemical supply contract", code)
        store.insert_row(
            "chem_supply_contracts",
            {
                "code": code,
                "plant_code": plant["code"],
                "chemical_code": chemical["code"],
                "supplier_code": supplier["code"],
                "role": role,
                "status": "active",
                "unit_price_cents": price_cents,
                "min_order_qty": specs.require_non_negative(min_order_qty, "min_order_qty"),
                "lead_time_days": lead,
                "starts_on": start,
                "ends_on": end,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "chem_contract", code, str(supplier["code"]))
    return get_contract(store, code)


_CONTRACT_SELECT = (
    "SELECT c.*, s.name AS supplier_name, s.status AS supplier_status,"
    " s.lead_time_days AS supplier_lead_time_days, ch.unit AS chemical_unit,"
    " COALESCE(c.lead_time_days, s.lead_time_days) AS effective_lead_time_days"
    " FROM chem_supply_contracts c JOIN chem_suppliers s ON s.code = c.supplier_code"
    " JOIN chemicals ch ON ch.code = c.chemical_code"
)


def _contract_payload(row: Row) -> Row:
    return {**row, "unit_price": specs.format_money(int(row["unit_price_cents"]))}


def get_contract(store: Store, code: str) -> Row:
    row = store.query_one(_CONTRACT_SELECT + " WHERE c.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("chemical supply contract", specs.require_code(code))
    return _contract_payload(row)


def list_contracts(
    store: Store,
    plant_code: str | None = None,
    chemical_code: str | None = None,
    status: str | None = None,
    role: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    chemical = specs.optional_code(chemical_code, "chemical")
    checked_status = specs.optional_choice(status, CONTRACT_STATUSES, "status")
    checked_role = specs.optional_choice(role, CONTRACT_ROLES, "role")
    rows = store.query_all(
        _CONTRACT_SELECT + " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR c.chemical_code = ?) AND (? IS NULL OR c.status = ?)"
        " AND (? IS NULL OR c.role = ?) ORDER BY c.plant_code, c.chemical_code, c.role, c.code",
        (
            plant,
            plant,
            chemical,
            chemical,
            checked_status,
            checked_status,
            checked_role,
            checked_role,
        ),
    )
    return [_contract_payload(row) for row in rows]


set_contract_status = entities.status_setter(
    CONTRACT_REGISTRY, CONTRACT_TRANSITIONS, CONTRACT_STATUSES, get_contract
)


def record_delivery(
    store: Store,
    actor: str | None,
    code: str,
    contract_code: str,
    ordered_on: str,
    promised_on: str,
    quantity: float,
    *,
    delivered_on: str | None = None,
    accepted_qty: float | None = None,
) -> Row:
    """Record a contracted delivery; status derives from acceptance.

    Accepted stock itself still moves through ``chemicals.receive_stock``.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    ordered = specs.parse_date(ordered_on, "ordered_on")
    promised = specs.parse_date(promised_on, "promised_on")
    if promised < ordered:
        raise invalid("promised_on", "must not precede ordered_on")
    delivered = specs.parse_date(delivered_on, "delivered_on") if delivered_on else None
    if delivered is not None and delivered < ordered:
        raise invalid("delivered_on", "must not precede ordered_on")
    qty = specs.require_positive(quantity, "quantity")
    accepted = qty if delivered is not None and accepted_qty is None else (accepted_qty or 0.0)
    accepted = specs.require_non_negative(accepted, "accepted_qty")
    if accepted > qty:
        raise invalid("accepted_qty", "cannot exceed the ordered quantity")
    if delivered is None and accepted:
        raise invalid("accepted_qty", "a pending delivery cannot accept stock")
    if delivered is None:
        status = "pending"
    elif accepted == 0:
        status = "rejected"
    elif accepted < qty:
        status = "partial"
    else:
        status = "delivered"
    with store.transaction():
        contract = get_contract(store, contract_code)
        if contract["status"] in ("expired", "terminated"):
            raise conflict(f"contract {contract['code']} is {contract['status']}")
        if store.exists("chem_supply_deliveries", code):
            raise duplicate("chemical supply delivery", code)
        store.insert_row(
            "chem_supply_deliveries",
            {
                "code": code,
                "contract_code": contract["code"],
                "ordered_on": ordered.isoformat(),
                "promised_on": promised.isoformat(),
                "delivered_on": delivered.isoformat() if delivered else None,
                "quantity": qty,
                "accepted_qty": accepted,
                "status": status,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "delivery", "chem_contract", str(contract["code"]), code)
    return next(
        d for d in list_deliveries(store, contract_code=str(contract["code"])) if d["code"] == code
    )


def _delivery_payload(row: Row) -> Row:
    delivered = row["delivered_on"]
    late_days = None
    lead_days = None
    if delivered:
        delivered_day = specs.parse_date(str(delivered), "delivered_on")
        late_days = (delivered_day - specs.parse_date(str(row["promised_on"]), "promised_on")).days
        lead_days = (delivered_day - specs.parse_date(str(row["ordered_on"]), "ordered_on")).days
    return {
        **row,
        "on_time": late_days is not None and late_days <= 0,
        "late_days": late_days,
        "actual_lead_time_days": lead_days,
        "fill_pct": round(100.0 * float(row["accepted_qty"]) / float(row["quantity"]), 2),
        "value_cents": specs.value_cents(float(row["accepted_qty"]), int(row["unit_price_cents"])),
    }


def list_deliveries(
    store: Store,
    contract_code: str | None = None,
    supplier_code: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    contract = specs.optional_code(contract_code, "contract")
    supplier = specs.optional_code(supplier_code, "supplier")
    checked = specs.optional_choice(status, DELIVERY_STATUSES, "status")
    rows = store.query_all(
        "SELECT d.*, c.plant_code, c.chemical_code, c.supplier_code,"
        " c.unit_price_cents FROM chem_supply_deliveries d"
        " JOIN chem_supply_contracts c ON c.code = d.contract_code"
        " WHERE (? IS NULL OR d.contract_code = ?)"
        " AND (? IS NULL OR c.supplier_code = ?) AND (? IS NULL OR d.status = ?)"
        " AND (? IS NULL OR d.ordered_on >= ?) AND (? IS NULL OR d.ordered_on <= ?)"
        " ORDER BY d.ordered_on DESC, d.code",
        (
            contract,
            contract,
            supplier,
            supplier,
            checked,
            checked,
            *specs.optional_date_range(since, until),
        ),
    )
    return [_delivery_payload(row) for row in rows]


def _rounded(value: Any) -> float | None:
    return round(float(value), 2) if value is not None else None


def supplier_reliability(store: Store, supplier_code: str) -> Row:
    """On-time, fill and lead-time performance for one supplier."""
    supplier = get_supplier(store, supplier_code)
    row = store.query_one_required(
        "SELECT COUNT(d.code) AS deliveries,"
        " COALESCE(SUM(d.status <> 'pending'), 0) AS completed,"
        " COALESCE(SUM(d.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(d.status = 'rejected'), 0) AS rejected,"
        " COALESCE(SUM(d.delivered_on IS NOT NULL"
        " AND d.delivered_on <= d.promised_on), 0) AS on_time,"
        " COALESCE(SUM(d.delivered_on > d.promised_on), 0) AS late,"
        " COALESCE(SUM(CASE WHEN d.status <> 'pending' THEN d.quantity ELSE 0 END), 0)"
        " AS ordered_qty,"
        " COALESCE(SUM(d.accepted_qty), 0) AS accepted_qty,"
        " AVG(julianday(d.delivered_on) - julianday(d.ordered_on)) AS avg_lead_days,"
        " AVG(MAX(julianday(d.delivered_on) - julianday(d.promised_on), 0))"
        " AS avg_late_days"
        " FROM chem_supply_deliveries d"
        " JOIN chem_supply_contracts c ON c.code = d.contract_code"
        " WHERE c.supplier_code = ?",
        (supplier["code"],),
    )
    completed = int(row["completed"])
    ordered_qty = float(row["ordered_qty"])
    return {
        "supplier_code": supplier["code"],
        "supplier_name": supplier["name"],
        "status": supplier["status"],
        "quoted_lead_time_days": supplier["lead_time_days"],
        "deliveries": int(row["deliveries"]),
        "completed": completed,
        "pending": int(row["pending"]),
        "rejected": int(row["rejected"]),
        "on_time": int(row["on_time"]),
        "late": int(row["late"]),
        "on_time_pct": round(100.0 * int(row["on_time"]) / completed, 2) if completed else None,
        "fill_pct": round(100.0 * float(row["accepted_qty"]) / ordered_qty, 2)
        if ordered_qty
        else None,
        "avg_actual_lead_time_days": _rounded(row["avg_lead_days"]),
        "avg_late_days": _rounded(row["avg_late_days"]),
        "partial": completed == 0,
    }
