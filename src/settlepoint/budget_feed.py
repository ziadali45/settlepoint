"""Budget actuals derived from the operational ledgers.

Manual actual entries drift from reality: the energy bill, chemical
dosing, work-order labour and parts, and sludge disposal costs are
already recorded where the work happens. This module derives a
plant-month's actual spend per budget category from those ledgers,
reconciles it against what was recorded by hand, and can post the
derived figures as budget actuals. Posting is idempotent: re-running
after the ledgers change posts only the difference, so the budget
never double-counts a month.
"""

from __future__ import annotations

import re
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_AUTO_PREFIX = "AUTO"


def _require_period(period: str) -> str:
    if not _PERIOD.match(period or ""):
        raise invalid("period", "must be YYYY-MM")
    return period


def _sum_cents(store: Store, sql: str, params: tuple[Any, ...]) -> tuple[int, int]:
    row = store.query_one_required(sql, params)
    return round(float(row["cents"] or 0)), int(row["entries"] or 0)


def derived_actuals(store: Store, plant_code: str, period: str) -> dict[str, Any]:
    """Per-category spend for one plant-month, from source ledgers."""
    plant = plants.get_plant(store, plant_code)
    period = _require_period(period)
    code = str(plant["code"])
    sources: dict[str, tuple[int, int, str]] = {}
    cents, entries = _sum_cents(
        store,
        "SELECT COALESCE(SUM(r.cost_cents), 0) AS cents, COUNT(*) AS entries"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE m.plant_code = ? AND substr(r.reading_date, 1, 7) = ?",
        (code, period),
    )
    sources["energy"] = (cents, entries, "energy readings")
    cents, entries = _sum_cents(
        store,
        "SELECT COALESCE(SUM(-mv.delta * c.unit_cost_cents), 0) AS cents,"
        " COUNT(*) AS entries"
        " FROM chemical_movements mv JOIN chemicals c ON c.code = mv.chemical_code"
        " WHERE mv.plant_code = ? AND mv.reason = 'dosing' AND mv.delta < 0"
        " AND substr(mv.created_at, 1, 7) = ?",
        (code, period),
    )
    sources["chemicals"] = (cents, entries, "dosing movements at unit cost")
    cents, entries = _sum_cents(
        store,
        "SELECT COALESCE(SUM(l.cost_cents), 0) AS cents, COUNT(*) AS entries"
        " FROM work_order_labour l JOIN work_orders w ON w.code = l.work_order_code"
        " WHERE w.plant_code = ? AND substr(l.worked_on, 1, 7) = ?",
        (code, period),
    )
    sources["labour"] = (cents, entries, "work-order labour")
    cents, entries = _sum_cents(
        store,
        "SELECT COALESCE(SUM(p.cost_cents), 0) AS cents, COUNT(*) AS entries"
        " FROM work_order_parts p JOIN work_orders w ON w.code = p.work_order_code"
        " WHERE w.plant_code = ? AND substr(p.created_at, 1, 7) = ?",
        (code, period),
    )
    sources["maintenance"] = (cents, entries, "work-order parts")
    cents, entries = _sum_cents(
        store,
        "SELECT COALESCE(SUM(cost_cents), 0) AS cents, COUNT(*) AS entries"
        " FROM sludge_batches"
        " WHERE plant_code = ? AND disposed_on IS NOT NULL"
        " AND substr(disposed_on, 1, 7) = ?",
        (code, period),
    )
    sources["sludge_disposal"] = (cents, entries, "disposed sludge batches")
    categories = [
        {
            "category": category,
            "derived_cents": sources[category][0],
            "source_entries": sources[category][1],
            "source": sources[category][2],
        }
        for category in specs.BUDGET_CATEGORIES
        if category in sources
    ]
    return {
        "plant_code": code,
        "period": period,
        "categories": categories,
        "total_derived_cents": sum(row["derived_cents"] for row in categories),
        "partial": all(row["source_entries"] == 0 for row in categories),
    }
