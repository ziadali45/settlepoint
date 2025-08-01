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
