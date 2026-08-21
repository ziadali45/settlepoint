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
from settlepoint.carbon_planning import parse_month
from settlepoint.store import Store

Row = dict[str, Any]
LEDGER_STATUSES = ("frozen", "superseded")


def month_bounds(month: str) -> tuple[date, date]:
    first = specs.parse_date(parse_month(month), "month")
    last_day = calendar.monthrange(first.year, first.month)[1]
    return first, date(first.year, first.month, last_day)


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
