"""Stock cover, reorder points and shortage risk for chemicals.

Consumption is the dosing ledger; safety stock is
z * sigma_daily * sqrt(lead days), zero-use days included.
"""

from __future__ import annotations

import json
import math
from datetime import date, timedelta
from typing import Any

from settlepoint import chem_supply, chemicals, plants, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.store import Store

Row = dict[str, Any]
SERVICE_LEVEL_Z = {90: 1.28, 95: 1.65, 99: 2.33}


def consumption_stats(
    store: Store, plant_code: str, chemical_code: str, as_of: str | None, window_days: int
) -> Row:
    """Mean and spread of daily dosing over the trailing window."""
    window = specs.require_int_between(window_days, "window_days", 1, 365)
    reference = specs.as_of_day(as_of)
    start = reference - timedelta(days=window - 1)
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    rows = store.query_all(
        "SELECT date(created_at) AS day, SUM(-delta) AS used"
        " FROM chemical_movements WHERE plant_code = ? AND chemical_code = ?"
        " AND reason = 'dosing' AND delta < 0"
        " AND date(created_at) BETWEEN ? AND ? GROUP BY day ORDER BY day",
        (plant["code"], chemical["code"], start.isoformat(), reference.isoformat()),
    )
    daily = {str(row["day"]): float(row["used"]) for row in rows}
    total = sum(daily.values())
    mean = total / window
    spread = sum((used - mean) ** 2 for used in daily.values())
    variance = (spread + (window - len(daily)) * mean**2) / window
    return {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "unit": chemical["unit"],
        "as_of": reference.isoformat(),
        "window_days": window,
        "window_start": start.isoformat(),
        "consumption_total": round(total, 3),
        "mean_daily_use": round(mean, 4),
        "sigma_daily_use": round(math.sqrt(variance), 4),
        "dosing_days": len(daily),
        "_mean": mean,
        "_sigma": math.sqrt(variance),
    }


def _in_force(contract: Row, as_of: str) -> bool:
    return (
        str(contract["starts_on"]) <= as_of
        and (contract["ends_on"] is None or str(contract["ends_on"]) >= as_of)
        and contract["supplier_status"] == "active"
    )


def active_contracts(store: Store, plant_code: str, chemical_code: str, as_of: str) -> list[Row]:
    contracts = chem_supply.list_contracts(store, plant_code, chemical_code, "active")
    return [contract for contract in contracts if _in_force(contract, as_of)]


def _contracts_for(store: Store, stats: Row) -> list[Row]:
    return active_contracts(
        store, str(stats["plant_code"]), str(stats["chemical_code"]), str(stats["as_of"])
    )


def _primary(contracts: list[Row]) -> Row | None:
    pool = [c for c in contracts if c["role"] == "primary"] or contracts
    if not pool:
        return None
    return min(pool, key=lambda c: (float(c["effective_lead_time_days"]), str(c["code"])))


def stock_cover(
    store: Store,
    plant_code: str,
    chemical_code: str,
    *,
    as_of: str | None = None,
    window_days: int = 30,
) -> Row:
    """Days of stock cover at recent mean daily dosing."""
    stats = consumption_stats(store, plant_code, chemical_code, as_of, window_days)
    stock = chemicals.stock_level(store, plant_code, chemical_code)
    contracts = _contracts_for(store, stats)
    primary = _primary(contracts)
    mean = float(stats.pop("_mean"))
    stats.pop("_sigma")
    cover = float(stock["quantity"]) / mean if mean else None
    lead = float(primary["effective_lead_time_days"]) if primary else None
    return {
        **stats,
        "stock_quantity": stock["quantity"],
        "stock_value_cents": stock["value_cents"],
        "cover_days": round(cover, 2) if cover is not None else None,
        "lead_time_days": lead,
        "primary_contract_code": primary["code"] if primary else None,
        "active_contracts": len(contracts),
        "cover_below_lead_time": bool(cover is not None and lead is not None and cover < lead),
        "partial": mean == 0 or primary is None,
    }


def reorder_point(
    store: Store,
    plant: str,
    chemical: str,
    *,
    as_of: str | None = None,
    window_days: int = 30,
    service_level: int = 95,
) -> Row:
    """Reorder point and safety stock from consumption history."""
    if service_level not in SERVICE_LEVEL_Z:
        raise invalid("service_level", "must be one of 90, 95, 99")
    stats = consumption_stats(store, plant, chemical, as_of, window_days)
    contracts = _contracts_for(store, stats)
    primary = _primary(contracts)
    if primary is None:
        raise conflict("no active supply contract; reorder point cannot be priced in lead time")
    mean = float(stats.pop("_mean"))
    sigma = float(stats.pop("_sigma"))
    if mean == 0:
        raise conflict("no dosing consumption in the window; reorder point is undefined")
    stock = chemicals.stock_level(store, plant, chemical)
    lead = float(primary["effective_lead_time_days"])
    safety = SERVICE_LEVEL_Z[service_level] * sigma * math.sqrt(lead)
    point = mean * lead + safety
    quantity = float(stock["quantity"])
    target = point + mean * lead
    order_qty = 0.0
    if quantity <= point:
        order_qty = max(float(primary["min_order_qty"]), target - quantity)
    return {
        **stats,
        "stock_quantity": quantity,
        "cover_days": round(quantity / mean, 2),
        "lead_time_days": lead,
        "primary_contract_code": primary["code"],
        "supplier_code": primary["supplier_code"],
        "service_level": service_level,
        "safety_stock": round(safety, 3),
        "reorder_point": round(point, 3),
        "needs_order": quantity <= point,
        "recommended_order_qty": round(order_qty, 3),
        "min_order_qty": primary["min_order_qty"],
        "order_value_cents": specs.value_cents(order_qty, int(primary["unit_price_cents"])),
        "partial": False,
    }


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
    contracts = active_contracts(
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
    cover = stock_cover(store, plant_code, chemical, as_of=as_of, window_days=window_days)
    dual = dual_sourcing_check(store, plant_code, chemical, as_of=cover["as_of"])
    on_time_pct: float | None = None
    if cover["primary_contract_code"]:
        contract = chem_supply.get_contract(store, str(cover["primary_contract_code"]))
        reliability = chem_supply.supplier_reliability(store, str(contract["supplier_code"]))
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
        if code in contracts_by_chemical and _in_force(contract, reference.isoformat()):
            contracts_by_chemical[code].append(contract)
    primaries = {code: _primary(contracts_by_chemical[code]) for code in codes}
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
