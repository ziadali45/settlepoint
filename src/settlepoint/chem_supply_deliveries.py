"""Contracted chemical deliveries and supplier reliability.

Suppliers and contracts stay in ``chem_supply``; this module owns
delivery recording against a contract and the on-time, fill and
lead-time performance derived from those deliveries.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
DELIVERY_STATUSES = ("pending", "delivered", "partial", "rejected")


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
    from settlepoint.chem_supply import get_contract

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
    from settlepoint.chem_supply import get_supplier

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
