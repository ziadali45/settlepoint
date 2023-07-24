"""Operating budgets and variance: plan versus actual by category.

Each plant budgets monthly by category (chemicals, energy,
maintenance, labour, sludge disposal, other). Actual spend is
recorded as dated entries - credits allowed, because rebates and
corrections are real - and variance is reported per category and
period with overspend flagged. Unbudgeted spend is shown as its own
line rather than hidden inside a category that had no plan.
"""

from __future__ import annotations

import re
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

_PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _require_period(period: str) -> str:
    if not _PERIOD.match(period or ""):
        raise invalid("period", "must be YYYY-MM")
    return period


def _require_cents(amount_cents: int, *, allow_negative: bool = False) -> int:
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
        raise invalid("amount_cents", "must be a whole number of cents")
    if amount_cents < 0 and not allow_negative:
        raise invalid("amount_cents", "must not be negative")
    if amount_cents == 0:
        raise invalid("amount_cents", "must not be zero")
    return amount_cents


def set_budget(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    category: str,
    period: str,
    amount_cents: int,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    category = specs.require_choice(category, specs.BUDGET_CATEGORIES, "category")
    period = _require_period(period)
    amount_cents = _require_cents(amount_cents)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        clash = store.query_one(
            "SELECT code FROM budgets WHERE plant_code = ? AND category = ? AND period = ?",
            (plant["code"], category, period),
        )
        if clash:
            raise duplicate("budget", str(clash["code"]))
        if store.exists("budgets", code):
            raise duplicate("budget", code)
        store.execute(
            "INSERT INTO budgets (code, plant_code, category, period,"
            " amount_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                category,
                period,
                amount_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "budget", code, f"{category} {period}")
    return store.fetch_code("budgets", "budget", code)


def record_actual(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    category: str,
    spent_on: str,
    amount_cents: int,
    description: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    category = specs.require_choice(category, specs.BUDGET_CATEGORIES, "category")
    day = specs.parse_date(spent_on, "spent_on")
    amount_cents = _require_cents(amount_cents, allow_negative=True)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("budget_actuals", code):
            raise duplicate("budget actual", code)
        store.execute(
            "INSERT INTO budget_actuals (code, plant_code, category, spent_on,"
            " amount_cents, description, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                category,
                day.isoformat(),
                amount_cents,
                description.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "budget_actual", code, f"{category} {amount_cents}")
    return store.fetch_code("budget_actuals", "budget actual", code)


def variance_report(store: Store, plant_code: str, period: str) -> dict[str, Any]:
    """Budget vs actual per category for one plant-month."""
    plant = plants.get_plant(store, plant_code)
    period = _require_period(period)
    budget_rows = store.query_all(
        "SELECT category, amount_cents FROM budgets"
        " WHERE plant_code = ? AND period = ? ORDER BY category",
        (plant["code"], period),
    )
    actual_rows = store.query_all(
        "SELECT category, COALESCE(SUM(amount_cents), 0) AS spent_cents,"
        " COUNT(*) AS entries FROM budget_actuals"
        " WHERE plant_code = ? AND substr(spent_on, 1, 7) = ?"
        " GROUP BY category ORDER BY category",
        (plant["code"], period),
    )
    budgets = {str(row["category"]): int(row["amount_cents"]) for row in budget_rows}
    actuals = {
        str(row["category"]): (int(row["spent_cents"]), int(row["entries"])) for row in actual_rows
    }
    categories = []
    for category in specs.BUDGET_CATEGORIES:
        if category not in budgets and category not in actuals:
            continue
        budget = budgets.get(category)
        spent, entries = actuals.get(category, (0, 0))
        categories.append(
            {
                "category": category,
                "budget_cents": budget,
                "spent_cents": spent,
                "entries": entries,
                "variance_cents": (budget - spent) if budget is not None else None,
                "spent_pct": round(100.0 * spent / budget, 2) if budget else None,
                "overspent": bool(budget is not None and spent > budget),
                "unbudgeted": budget is None and spent != 0,
            }
        )
    total_budget = sum(budgets.values())
    total_spent = sum(spent for spent, _ in actuals.values())
    return {
        "plant_code": plant["code"],
        "period": period,
        "categories": categories,
        "total_budget_cents": total_budget,
        "total_spent_cents": total_spent,
        "total_variance_cents": total_budget - total_spent,
        "overspent_categories": [row["category"] for row in categories if row["overspent"]],
        "unbudgeted_categories": [row["category"] for row in categories if row["unbudgeted"]],
        "partial": not budgets,
    }
