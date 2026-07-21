"""Dual-sourcing and shortage risk for chemical supply.

Cover, consumption and reorder points live in
``chem_supply_risk``; this module scores how exposed a plant is
when supply fails: whether two independent suppliers can cover a
chemical, and the shortage risk score built from cover, sourcing
and primary-supplier reliability.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from settlepoint import (
    chem_supply,
    chem_supply_deliveries,
    chem_supply_risk,
    chemicals,
    plants,
    specs,
)
from settlepoint.errors import not_found
from settlepoint.store import Store

Row = dict[str, Any]


def _dual_payload(
    plant_code: str, chemical_code: str, reference: date, contracts: list[Row]
) -> Row:
    """Dual-sourcing verdict from already-fetched active contracts."""
    suppliers = sorted({str(contract["supplier_code"]) for contract in contracts})
    primaries = [c for c in contracts if c["role"] == "primary"]
    alternates = [c for c in contracts if c["role"] == "alternate"]
    problems = []
    if not primaries:
        problems.append("no_primary_contract")
    if not alternates:
        problems.append("no_alternate_contract")
    if len(suppliers) < 2:
        problems.append("single_supplier")
    expiring = [
        str(contract["code"])
        for contract in contracts
        if contract["ends_on"] is not None
        and (specs.parse_date(str(contract["ends_on"]), "ends_on") - reference).days <= 30
    ]
    if expiring:
        problems.append("contract_expiring_within_30_days")
    return {
        "plant_code": plant_code,
        "chemical_code": chemical_code,
        "as_of": reference.isoformat(),
        "active_contracts": len(contracts),
        "suppliers": suppliers,
        "supplier_count": len(suppliers),
        "primary_contracts": [str(c["code"]) for c in primaries],
        "alternate_contracts": [str(c["code"]) for c in alternates],
        "expiring_contracts": expiring,
        "dual_sourced": len(suppliers) >= 2 and bool(primaries) and bool(alternates),
        "problems": problems,
        "partial": not contracts,
    }


def dual_sourcing_check(
    store: Store, plant_code: str, chemical_code: str, *, as_of: str | None = None
) -> Row:
    """Whether two independent suppliers can cover this chemical."""
    reference = specs.as_of_day(as_of)
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    contracts = chem_supply_risk.active_contracts(
        store, str(plant["code"]), str(chemical["code"]), reference.isoformat()
    )
    return _dual_payload(str(plant["code"]), str(chemical["code"]), reference, contracts)


def _risk_payload(
    cover: Row, dual: Row, has_primary: bool, primary_on_time_pct: float | None
) -> Row:
    """Score one chemical from fetched cover, sourcing and reliability.

    ``cover`` carries the stock-cover fields the score reads; the
    single-chemical and batched paths both build it, so their
    payloads cannot drift apart.
    """
    factors: list[Row] = []

    def add(name: str, points: float, detail: str) -> None:
        if points:
            factors.append({"factor": name, "points": round(points, 2), "detail": detail})

    cover_days = cover["cover_days"]
    lead = cover["lead_time_days"]
    if cover_days is None:
        add("no_consumption_history", 15, "cover cannot be measured")
    elif lead is not None and cover_days < lead:
        add("cover_below_lead_time", 40, f"{cover_days} days cover vs {lead} days lead")
    elif lead is not None and cover_days < 2 * lead:
        add("cover_below_twice_lead_time", 20, f"{cover_days} days cover vs {lead} days lead")
    elif cover_days < 14:
        add("cover_below_14_days", 10, f"{cover_days} days cover")
    if not dual["dual_sourced"]:
        add("not_dual_sourced", 25, ", ".join(dual["problems"]) or "single source")
    if dual["expiring_contracts"]:
        add("contract_expiring", 10, ", ".join(dual["expiring_contracts"]))
    if has_primary:
        on_time = primary_on_time_pct
        if on_time is None:
            add("no_delivery_history", 10, "primary supplier has no completed deliveries")
        elif on_time < 80:
            add("poor_on_time", 15, f"on-time {on_time}%")
        elif on_time < 95:
            add("mediocre_on_time", 7, f"on-time {on_time}%")
    else:
        add("no_primary_contract", 15, "no active primary contract")
    score = min(100.0, sum(float(factor["points"]) for factor in factors))
    band = (
        "critical"
        if score >= 70
        else "high"
        if score >= 45
        else "moderate"
        if score >= 20
        else "low"
    )
    return {
        "plant_code": cover["plant_code"],
        "chemical_code": cover["chemical_code"],
        "as_of": cover["as_of"],
        "window_days": cover["window_days"],
        "cover_days": cover_days,
        "lead_time_days": lead,
        "stock_quantity": cover["stock_quantity"],
        "unit": cover["unit"],
        "dual_sourced": dual["dual_sourced"],
        "primary_on_time_pct": primary_on_time_pct if has_primary else None,
        "risk_score": round(score, 2),
        "risk_band": band,
        "factors": factors,
        "partial": bool(cover["partial"]),
    }


def shortage_risk(
    store: Store, plant_code: str, chemical: str, *, as_of: str | None = None, window_days: int = 30
) -> Row:
    """Shortage risk score 0-100 from cover, sourcing and reliability."""
    cover = chem_supply_risk.stock_cover(
        store, plant_code, chemical, as_of=as_of, window_days=window_days
    )
    dual = dual_sourcing_check(store, plant_code, chemical, as_of=cover["as_of"])
    on_time_pct: float | None = None
    if cover["primary_contract_code"]:
        contract = chem_supply.get_contract(store, str(cover["primary_contract_code"]))
        reliability = chem_supply_deliveries.supplier_reliability(
            store, str(contract["supplier_code"])
        )
        on_time_pct = reliability["on_time_pct"]
    return _risk_payload(cover, dual, bool(cover["primary_contract_code"]), on_time_pct)


def shortage_risks(
    store: Store,
    plant_code: str,
    chemical_codes: list[str],
    *,
    as_of: str | None = None,
    window_days: int = 30,
) -> list[Row]:
    """Shortage risk for many chemicals at one plant, batched.

    The summary path: consumption, stock, contracts and supplier
    reliability are each one set-based query grouped by chemical
    or supplier, so the query count does not grow with the number
    of chemicals. Rows match :func:`shortage_risk` exactly, in
    the order the codes were given.
    """
    window = specs.require_int_between(window_days, "window_days", 1, 365)
    reference = specs.as_of_day(as_of)
    plant = plants.get_plant(store, plant_code)
    codes = [specs.require_code(code) for code in chemical_codes]
    if not codes:
        return []
    bound = json.dumps(codes)
    units = {
        str(row["code"]): row["unit"]
        for row in store.query_all(
            "SELECT code, unit FROM chemicals WHERE code IN (SELECT value FROM json_each(?))",
            (bound,),
        )
    }
    for code in codes:
        if code not in units:
            raise not_found("chemical", code)
    start = reference - timedelta(days=window - 1)
    daily: dict[str, list[float]] = {code: [] for code in codes}
    for row in store.query_all(
        "SELECT chemical_code, date(created_at) AS day, SUM(-delta) AS used"
        " FROM chemical_movements WHERE plant_code = ?"
        " AND chemical_code IN (SELECT value FROM json_each(?))"
        " AND reason = 'dosing' AND delta < 0"
        " AND date(created_at) BETWEEN ? AND ?"
        " GROUP BY chemical_code, day ORDER BY chemical_code, day",
        (plant["code"], bound, start.isoformat(), reference.isoformat()),
    ):
        daily[str(row["chemical_code"])].append(float(row["used"]))
    stock = {
        str(row["chemical_code"]): float(row["quantity"])
        for row in store.query_all(
            "SELECT chemical_code, quantity FROM chemical_stock WHERE plant_code = ?"
            " AND chemical_code IN (SELECT value FROM json_each(?))",
            (plant["code"], bound),
        )
    }
    contracts_by_chemical: dict[str, list[Row]] = {code: [] for code in codes}
    for contract in chem_supply.list_contracts(store, str(plant["code"]), None, "active"):
        code = str(contract["chemical_code"])
        if code in contracts_by_chemical and chem_supply_risk._in_force(
            contract, reference.isoformat()
        ):
            contracts_by_chemical[code].append(contract)
    primaries = {code: chem_supply_risk._primary(contracts_by_chemical[code]) for code in codes}
    suppliers = sorted({str(primary["supplier_code"]) for primary in primaries.values() if primary})
    on_time_pct: dict[str, float | None] = {}
    if suppliers:
        for row in store.query_all(
            "SELECT c.supplier_code,"
            " COALESCE(SUM(d.status <> 'pending'), 0) AS completed,"
            " COALESCE(SUM(d.delivered_on IS NOT NULL"
            " AND d.delivered_on <= d.promised_on), 0) AS on_time"
            " FROM chem_supply_deliveries d"
            " JOIN chem_supply_contracts c ON c.code = d.contract_code"
            " WHERE c.supplier_code IN (SELECT value FROM json_each(?))"
            " GROUP BY c.supplier_code",
            (json.dumps(suppliers),),
        ):
            completed = int(row["completed"])
            on_time_pct[str(row["supplier_code"])] = (
                round(100.0 * int(row["on_time"]) / completed, 2) if completed else None
            )
    risks = []
    for code in codes:
        mean = sum(daily[code]) / window
        quantity = stock.get(code, 0.0)
        primary = primaries[code]
        cover = {
            "plant_code": plant["code"],
            "chemical_code": code,
            "as_of": reference.isoformat(),
            "window_days": window,
            "cover_days": round(quantity / mean, 2) if mean else None,
            "lead_time_days": float(primary["effective_lead_time_days"]) if primary else None,
            "stock_quantity": quantity,
            "unit": units[code],
            "partial": mean == 0 or primary is None,
        }
        dual = _dual_payload(str(plant["code"]), code, reference, contracts_by_chemical[code])
        pct = on_time_pct.get(str(primary["supplier_code"])) if primary else None
        risks.append(_risk_payload(cover, dual, primary is not None, pct))
    return risks
