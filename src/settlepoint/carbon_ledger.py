"""Measured carbon accounting: scope split and the frozen ledger.

Emissions are split the way operators actually manage them:
purchased electricity, direct fuels burned on site (gas, diesel and
biogas combustion), and embodied emissions in dosed chemicals.
Solar generation is reported as avoided grid import, never netted
off the total. Every line names the factor version and basis
(registry, planning default, or missing) behind its figure, and a
closed ledger month freezes those lines so later factor revisions
cannot quietly rewrite history; correcting a month is an explicit
restatement that supersedes the frozen row with a stated reason.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from settlepoint import carbon_factors, specs
from settlepoint.carbon_planning import parse_month
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
FUEL_KINDS = ("natural_gas", "diesel", "biogas")
LEDGER_STATUSES = ("frozen", "superseded")


def _period(since: str, until: str) -> tuple[date, date]:
    start = specs.parse_date(since, "since")
    end = specs.parse_date(until, "until")
    if end < start:
        raise invalid("until", "must not precede since")
    return start, end


def _energy_lines(
    store: Store, plant: str, start: date, end: date, factors: list[Row]
) -> list[Row]:
    rows = store.query_all(
        "SELECT m.kind, m.unit, r.reading_date, SUM(r.consumption) AS consumption,"
        " COUNT(*) AS readings FROM energy_readings r"
        " JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE m.plant_code = ? AND r.reading_date BETWEEN ? AND ?"
        " GROUP BY m.kind, m.unit, r.reading_date ORDER BY m.kind, r.reading_date",
        (plant, start.isoformat(), end.isoformat()),
    )
    lines: dict[tuple[str, str | None, str], Row] = {}
    for row in rows:
        day = specs.parse_date(str(row["reading_date"]), "reading_date")
        value, code, basis = carbon_factors.resolve(factors, str(row["kind"]), None, day)
        key = (str(row["kind"]), code, basis)
        line = lines.setdefault(
            key,
            {
                "source_key": str(row["kind"]) if code is None else f"{row['kind']}:{code}",
                "source_kind": row["kind"],
                "chemical_code": None,
                "consumption": 0.0,
                "unit": row["unit"],
                "factor_kg_per_unit": value,
                "factor_code": code,
                "basis": basis,
                "emissions_kg": 0.0,
                "readings": 0,
            },
        )
        consumption = float(row["consumption"])
        line["consumption"] += consumption
        line["readings"] += int(row["readings"])
        if value is not None:
            line["emissions_kg"] += consumption * value
    return list(lines.values())


def _chemical_lines(
    store: Store, plant: str, start: date, end: date, factors: list[Row]
) -> list[Row]:
    rows = store.query_all(
        "SELECT mv.chemical_code, c.unit, substr(mv.created_at, 1, 10) AS dosed_on,"
        " SUM(-mv.delta) AS quantity FROM chemical_movements mv"
        " JOIN chemicals c ON c.code = mv.chemical_code"
        " WHERE mv.plant_code = ? AND mv.reason = 'dosing'"
        " AND substr(mv.created_at, 1, 10) BETWEEN ? AND ?"
        " GROUP BY mv.chemical_code, c.unit, dosed_on ORDER BY mv.chemical_code, dosed_on",
        (plant, start.isoformat(), end.isoformat()),
    )
    lines: dict[tuple[str, str | None, str], Row] = {}
    for row in rows:
        day = specs.parse_date(str(row["dosed_on"]), "dosed_on")
        chemical = str(row["chemical_code"])
        value, code, basis = carbon_factors.resolve(factors, "chemical", chemical, day)
        key = (chemical, code, basis)
        line = lines.setdefault(
            key,
            {
                "source_key": f"chemical:{chemical}" + (f":{code}" if code else ""),
                "source_kind": "chemical",
                "chemical_code": chemical,
                "consumption": 0.0,
                "unit": row["unit"],
                "factor_kg_per_unit": value,
                "factor_code": code,
                "basis": basis,
                "emissions_kg": 0.0,
                "readings": 0,
            },
        )
        quantity = float(row["quantity"])
        line["consumption"] += quantity
        if value is not None:
            line["emissions_kg"] += quantity * value
    return list(lines.values())


def scope_report(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Scope-split emissions for a plant and period, factors stated."""
    plant = get_plant(store, plant_code)
    start, end = _period(since, until)
    factors = carbon_factors.load_factors(store)
    lines = _energy_lines(store, str(plant["code"]), start, end, factors)
    lines += _chemical_lines(store, str(plant["code"]), start, end, factors)
    buckets = {"purchased_electricity_kg": 0.0, "direct_fuels_kg": 0.0, "chemical_embodied_kg": 0.0}
    avoided = 0.0
    for line in lines:
        kind = str(line["source_kind"])
        if kind == "electricity":
            buckets["purchased_electricity_kg"] += float(line["emissions_kg"])
        elif kind in FUEL_KINDS:
            buckets["direct_fuels_kg"] += float(line["emissions_kg"])
        elif kind == "chemical":
            buckets["chemical_embodied_kg"] += float(line["emissions_kg"])
        elif kind == "solar":
            grid, _code, _basis = carbon_factors.resolve(factors, "electricity", None, end)
            avoided += float(line["consumption"]) * float(grid or 0.0)
        line["consumption"] = round(float(line["consumption"]), 3)
        line["emissions_kg"] = round(float(line["emissions_kg"]), 3)
    flow = store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS flow_m3 FROM flow_readings"
        " WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    meters = store.query_one_required(
        "SELECT COUNT(*) AS meters FROM energy_meters WHERE plant_code = ?", (plant["code"],)
    )
    total = sum(buckets.values())
    missing = sorted(str(line["chemical_code"]) for line in lines if line["basis"] == "missing")
    defaulted = sorted({str(line["source_kind"]) for line in lines if line["basis"] == "default"})
    readings = sum(int(line["readings"]) for line in lines)
    days = (end - start).days + 1
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "days": days,
        "lines": lines,
        **{key: round(value, 3) for key, value in buckets.items()},
        "total_kg": round(total, 3),
        "total_tonnes": round(total / 1000.0, 4),
        "avoided_kg": round(avoided, 3),
        "flow_m3": round(float(flow["flow_m3"]), 3),
        "flow_days": int(flow["days"]),
        "kg_co2e_per_m3": round(total / float(flow["flow_m3"]), 6) if flow["flow_m3"] else None,
        "energy_meters": int(meters["meters"]),
        "energy_readings": readings,
        "missing_chemical_factors": missing,
        "default_factor_kinds": defaulted,
        "basis": "registry factors where in force, planning defaults otherwise;"
        " solar avoided reported separately, never netted",
        "partial": bool(missing) or readings == 0 or int(flow["days"]) < days,
    }


def month_bounds(month: str) -> tuple[date, date]:
    first = specs.parse_date(parse_month(month), "month")
    last_day = calendar.monthrange(first.year, first.month)[1]
    return first, date(first.year, first.month, last_day)
