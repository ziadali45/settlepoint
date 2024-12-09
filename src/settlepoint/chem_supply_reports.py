"""Chemical supply reporting: summary, monthly trend, ranking."""

from __future__ import annotations

from typing import Any

from settlepoint import chem_supply_risk, plants, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]

_DELIVERY_TOTALS = (
    "COUNT(d.code) AS deliveries,"
    " COALESCE(SUM(d.status <> 'pending'), 0) AS completed,"
    " COALESCE(SUM(d.delivered_on IS NOT NULL"
    " AND d.delivered_on <= d.promised_on), 0) AS on_time,"
    " COALESCE(SUM(d.status = 'rejected'), 0) AS rejected,"
    " COALESCE(SUM(CAST(ROUND(d.accepted_qty * c.unit_price_cents)"
    " AS INTEGER)), 0) AS spend_cents"
)
_DELIVERY_JOIN = (
    " FROM chem_supply_deliveries d JOIN chem_supply_contracts c ON c.code = d.contract_code"
)


def _dress(row: Row) -> Row:
    completed = int(row["completed"])
    return {
        **row,
        "deliveries": int(row["deliveries"]),
        "completed": completed,
        "on_time": int(row["on_time"]),
        "rejected": int(row["rejected"]),
        "spend_cents": int(row["spend_cents"]),
        "spend": specs.format_money(int(row["spend_cents"])),
        "on_time_pct": round(100.0 * int(row["on_time"]) / completed, 2) if completed else None,
    }


def chem_supply_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Deliveries, spend and shortage risk for one plant period."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    totals = store.query_one_required(
        f"SELECT {_DELIVERY_TOTALS}"
        + _DELIVERY_JOIN
        + " WHERE c.plant_code = ? AND d.ordered_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    contracts = store.query_one_required(
        "SELECT COUNT(*) AS contracts,"
        " COALESCE(SUM(status = 'active'), 0) AS active_contracts,"
        " COUNT(DISTINCT supplier_code) AS suppliers,"
        " COUNT(DISTINCT chemical_code) AS chemicals"
        " FROM chem_supply_contracts WHERE plant_code = ?",
        (plant["code"],),
    )
    chemical_rows = store.query_all(
        "SELECT DISTINCT chemical_code FROM chem_supply_contracts"
        " WHERE plant_code = ? AND status = 'active' ORDER BY chemical_code",
        (plant["code"],),
    )
    risks = [
        chem_supply_risk.shortage_risk(
            store, str(plant["code"]), str(row["chemical_code"]), as_of=end
        )
        for row in chemical_rows
    ]
    at_risk = [risk for risk in risks if risk["risk_band"] in ("high", "critical")]
    result = _dress(totals)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        **result,
        "contracts": int(contracts["contracts"]),
        "active_contracts": int(contracts["active_contracts"]),
        "suppliers": int(contracts["suppliers"]),
        "chemicals": int(contracts["chemicals"]),
        "risks": risks,
        "at_risk_chemicals": [str(risk["chemical_code"]) for risk in at_risk],
        "max_risk_score": max((float(risk["risk_score"]) for risk in risks), default=None),
        "partial": result["deliveries"] == 0 or not risks,
    }


def chem_supply_trend(store: Store, plant_code: str) -> Row:
    """Monthly contracted deliveries and spend for one plant."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        f"SELECT substr(d.ordered_on, 1, 7) AS month, {_DELIVERY_TOTALS}"
        + _DELIVERY_JOIN
        + " WHERE c.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [_dress(row) for row in rows]
    return {
        "plant_code": plant["code"],
        "months": months,
        "total_spend_cents": sum(int(month["spend_cents"]) for month in months),
        "partial": not months,
    }


def compare_chem_supply(store: Store, since: str, until: str) -> Row:
    """Rank plants by contracted-delivery on-time percentage."""
    return ranking.compare_plants(
        store, since, until, chem_supply_summary, "on_time_pct", "best_on_time_plant"
    )
