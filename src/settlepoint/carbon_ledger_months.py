"""Frozen carbon ledger months: closing, restatement, lookup.

Closing a month freezes the scope-split lines measured by
``carbon_ledger`` so later factor revisions cannot quietly
rewrite history; correcting a month is an explicit restatement
that supersedes the frozen row with a stated reason.
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from settlepoint import specs
from settlepoint.carbon_ledger import scope_report
from settlepoint.carbon_planning import parse_month
from settlepoint.errors import conflict, duplicate
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
LEDGER_STATUSES = ("frozen", "superseded")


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
