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

from settlepoint import budgets, plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_AUTO_PREFIX = "AUTO"


def _require_period(period: str) -> str:
    if not _PERIOD.match(period or ""):
        raise invalid("period", "must be YYYY-MM")
    return period


def _sum_cents(store: Store, sql: str, params: tuple[Any, ...]) -> tuple[int, int]:
    row = store.query_one_required(sql, params)
    return specs.value_cents(float(row["cents"] or 0), 1), int(row["entries"] or 0)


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


def _recorded(store: Store, plant_code: str, period: str) -> dict[str, dict[str, int]]:
    rows = store.query_all(
        "SELECT category,"
        " COALESCE(SUM(amount_cents), 0) AS total_cents,"
        " COALESCE(SUM(CASE WHEN code LIKE ? THEN amount_cents END), 0) AS auto_cents,"
        " COUNT(*) AS entries"
        " FROM budget_actuals WHERE plant_code = ? AND substr(spent_on, 1, 7) = ?"
        " GROUP BY category",
        (f"{_AUTO_PREFIX}-%", plant_code, period),
    )
    return {
        str(row["category"]): {
            "total_cents": int(row["total_cents"]),
            "auto_cents": int(row["auto_cents"]),
            "entries": int(row["entries"]),
        }
        for row in rows
    }


def reconcile_actuals(store: Store, plant_code: str, period: str) -> dict[str, Any]:
    """Derived ledger spend versus recorded actuals, per category."""
    derived = derived_actuals(store, plant_code, period)
    recorded = _recorded(store, str(derived["plant_code"]), str(derived["period"]))
    categories = []
    for row in derived["categories"]:
        category = str(row["category"])
        rec = recorded.get(category, {"total_cents": 0, "auto_cents": 0, "entries": 0})
        manual = rec["total_cents"] - rec["auto_cents"]
        categories.append(
            {
                **row,
                "recorded_cents": rec["total_cents"],
                "auto_posted_cents": rec["auto_cents"],
                "manual_cents": manual,
                "unrecorded_cents": int(row["derived_cents"]) - rec["auto_cents"],
                "recorded_entries": rec["entries"],
            }
        )
    return {
        "plant_code": derived["plant_code"],
        "period": derived["period"],
        "categories": categories,
        "total_derived_cents": derived["total_derived_cents"],
        "total_recorded_cents": sum(c["recorded_cents"] for c in categories),
        "total_unrecorded_cents": sum(c["unrecorded_cents"] for c in categories),
        "partial": derived["partial"],
    }


def post_derived_actuals(
    store: Store, actor: str | None, plant_code: str, period: str
) -> dict[str, Any]:
    """Post derived spend as budget actuals; safe to re-run.

    Each category gets one auto entry for the unrecorded difference
    (negative when the ledgers shrank, e.g. a corrected reading), so
    the auto-posted total always equals the current derived total.
    Manual entries are left untouched and reported separately.
    """
    actor = require_actor(actor)
    posted = []
    # Reconcile inside the write transaction: BEGIN IMMEDIATE holds
    # the writer lock from the read onwards, so the differences
    # posted below cannot be computed from a snapshot another
    # writer has already moved.
    with store.transaction():
        reconciliation = reconcile_actuals(store, plant_code, period)
        plant = str(reconciliation["plant_code"])
        period = str(reconciliation["period"])
        for row in reconciliation["categories"]:
            difference = int(row["unrecorded_cents"])
            if difference == 0:
                continue
            category = str(row["category"])
            base_code = f"{_AUTO_PREFIX}-{plant}-{period}-{category.upper()}"
            existing = store.query_one_required(
                "SELECT COUNT(*) AS n FROM budget_actuals WHERE substr(code, 1, ?) = ?",
                (len(base_code), base_code),
            )
            suffix = "" if int(existing["n"]) == 0 else f"-{int(existing['n']) + 1}"
            code = f"{base_code}{suffix}"
            entry = budgets.record_actual(
                store,
                actor,
                code,
                plant,
                category,
                f"{period}-01",
                difference,
                description=f"derived from {row['source']}",
            )
            posted.append(entry)
    after = reconcile_actuals(store, plant, period)
    return {
        "plant_code": plant,
        "period": period,
        "posted": posted,
        "posted_count": len(posted),
        "posted_cents": sum(int(entry["amount_cents"]) for entry in posted),
        "reconciliation": after,
        "partial": after["partial"],
    }
