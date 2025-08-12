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


def _accumulate(
    lines: dict[tuple[str, str | None, str], Row],
    key: tuple[str, str | None, str],
    source_key: str,
    kind: str,
    chemical: str | None,
    unit: object,
    resolved: tuple[float | None, str | None, str],
    amount: float,
) -> Row:
    """Add one dated quantity to its factor-version line."""
    value, code, basis = resolved
    line = lines.setdefault(
        key,
        {
            "source_key": source_key,
            "source_kind": kind,
            "chemical_code": chemical,
            "consumption": 0.0,
            "unit": unit,
            "factor_kg_per_unit": value,
            "factor_code": code,
            "basis": basis,
            "emissions_kg": 0.0,
            "readings": 0,
        },
    )
    line["consumption"] += amount
    if value is not None:
        line["emissions_kg"] += amount * value
    return line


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
        resolved = carbon_factors.resolve(factors, str(row["kind"]), None, day)
        source_key = str(row["kind"]) + (f":{resolved[1]}" if resolved[1] else "")
        line = _accumulate(
            lines,
            (str(row["kind"]), resolved[1], resolved[2]),
            source_key,
            str(row["kind"]),
            None,
            row["unit"],
            resolved,
            float(row["consumption"]),
        )
        line["readings"] += int(row["readings"])
    return list(lines.values())


def _chemical_lines(
    store: Store, plant: str, since: date, until: date, factors: list[Row]
) -> list[Row]:
    rows = store.query_all(
        "SELECT mv.chemical_code, c.unit, substr(mv.created_at, 1, 10) AS dosed_on,"
        " SUM(-mv.delta) AS quantity FROM chemical_movements mv"
        " JOIN chemicals c ON c.code = mv.chemical_code"
        " WHERE mv.plant_code = ? AND mv.reason = 'dosing'"
        " AND substr(mv.created_at, 1, 10) BETWEEN ? AND ?"
        " GROUP BY mv.chemical_code, c.unit, dosed_on ORDER BY mv.chemical_code, dosed_on",
        (plant, since.isoformat(), until.isoformat()),
    )
    lines: dict[tuple[str, str | None, str], Row] = {}
    for row in rows:
        day = specs.parse_date(str(row["dosed_on"]), "dosed_on")
        chemical = str(row["chemical_code"])
        resolved = carbon_factors.resolve(factors, "chemical", chemical, day)
        source_key = f"chemical:{chemical}" + (f":{resolved[1]}" if resolved[1] else "")
        _accumulate(
            lines,
            (chemical, resolved[1], resolved[2]),
            source_key,
            "chemical",
            chemical,
            row["unit"],
            resolved,
            float(row["quantity"]),
        )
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


def _freeze(
    store: Store,
    actor: str,
    code: str,
    plant_code: str,
    month: str,
    restates: str | None,
    reason: str,
) -> Row:
    first, last = month_bounds(month)
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("carbon_ledger_months", code):
            raise duplicate("carbon ledger month", code)
        frozen = store.query_one(
            "SELECT code FROM carbon_ledger_months WHERE plant_code = ?"
            " AND month_start = ? AND status = 'frozen'",
            (plant["code"], first.isoformat()),
        )
        if restates is None and frozen is not None:
            raise conflict(
                f"{plant['code']} {month} is already frozen as {frozen['code']}; restate it"
            )
        if restates is not None and (frozen is None or frozen["code"] != restates):
            raise conflict(f"{restates} is not the frozen month for {plant['code']} {month}")
        report = scope_report(store, str(plant["code"]), first.isoformat(), last.isoformat())
        if restates is not None:
            store.execute(
                "UPDATE carbon_ledger_months SET status = 'superseded' WHERE code = ?", (restates,)
            )
        store.insert_row(
            "carbon_ledger_months",
            {
                "code": code,
                "plant_code": plant["code"],
                "month_start": first.isoformat(),
                "status": "frozen",
                "total_kg": report["total_kg"],
                "purchased_electricity_kg": report["purchased_electricity_kg"],
                "direct_fuels_kg": report["direct_fuels_kg"],
                "chemical_embodied_kg": report["chemical_embodied_kg"],
                "avoided_kg": report["avoided_kg"],
                "flow_m3": report["flow_m3"],
                "energy_readings": report["energy_readings"],
                "partial": 1 if report["partial"] else 0,
                "factor_basis": report["basis"],
                "restates_code": restates,
                "restatement_reason": reason,
                "closed_by": actor,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        for line in report["lines"]:
            store.insert_reading(
                "carbon_ledger_lines",
                {
                    "ledger_code": code,
                    "source_key": line["source_key"],
                    "source_kind": line["source_kind"],
                    "chemical_code": line["chemical_code"],
                    "consumption": line["consumption"],
                    "unit": line["unit"],
                    "factor_kg_per_unit": line["factor_kg_per_unit"],
                    "factor_code": line["factor_code"],
                    "basis": line["basis"],
                    "emissions_kg": line["emissions_kg"],
                },
            )
        action = "ledger_restate" if restates else "ledger_close"
        store.audit(actor, action, "carbon_ledger_month", code, f"{plant['code']} {month}")
    return get_ledger_month(store, code)


def close_ledger_month(
    store: Store, actor: str | None, code: str, plant_code: str, ledger_month: str
) -> Row:
    """Freeze one plant-month from measured data and current factors."""
    return _freeze(
        store, require_actor(actor), specs.require_code(code), plant_code, ledger_month, None, ""
    )


def restate_ledger_month(
    store: Store, actor: str | None, code: str, restates_code: str, restatement_reason: str
) -> Row:
    """Supersede a frozen month with a recomputation and stated reason."""
    actor = require_actor(actor)
    reason = specs.require_text(restatement_reason, "restatement_reason")
    old = store.fetch_code("carbon_ledger_months", "carbon ledger month", restates_code)
    month = str(old["month_start"])[:7]
    return _freeze(
        store,
        actor,
        specs.require_code(code),
        str(old["plant_code"]),
        month,
        str(old["code"]),
        reason,
    )


def get_ledger_month(store: Store, code: str) -> Row:
    month = store.fetch_code("carbon_ledger_months", "carbon ledger month", code)
    lines = store.query_all(
        "SELECT * FROM carbon_ledger_lines WHERE ledger_code = ? ORDER BY source_key",
        (month["code"],),
    )
    flow = float(month["flow_m3"])
    return {
        **month,
        "month": str(month["month_start"])[:7],
        "partial": bool(month["partial"]),
        "kg_co2e_per_m3": round(float(month["total_kg"]) / flow, 6) if flow else None,
        "lines": lines,
    }


def list_ledger_months(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    rows = store.list_rows(
        "carbon_ledger_months",
        "plant_code, month_start, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, LEDGER_STATUSES, "status"),
        },
    )
    for row in rows:
        row["month"] = str(row["month_start"])[:7]
        row["partial"] = bool(row["partial"])
    return rows
