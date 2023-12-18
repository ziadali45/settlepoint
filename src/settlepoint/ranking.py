"""Shared summary, trend and plant-ranking shapes.

Daily-reading modules (chlorination, CHP, dewatering, recycled
water and their successors) all answer the same three questions:
how did one plant do over a period, how does that look month by
month, and how do plants rank against each other. The arithmetic
that is genuinely identical lives here once; each module keeps
only its own verdict rules and metric definitions, so a ranking
fix (for example, plants with no data sorting last) lands
everywhere instead of in one copy.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from settlepoint import plants, specs
from settlepoint.store import Store

Row = dict[str, Any]
SummaryFn = Callable[[Store, str, str, str], Row]


def pct(numerator: float, denominator: float, digits: int = 1) -> float | None:
    """Percentage, or ``None`` when there is nothing to divide by.

    Returning ``None`` rather than 0 keeps "no data" distinct from
    "measured zero" in every summary that uses this.
    """
    if not denominator:
        return None
    return round(100.0 * numerator / denominator, digits)


def mean(values: Sequence[float], digits: int = 3) -> float | None:
    """Rounded mean of measured values, ``None`` for an empty set."""
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def total(rows: Iterable[Row], key: str, digits: int = 2) -> float:
    """Rounded sum of one numeric field across rows."""
    return round(sum(float(row[key]) for row in rows), digits)


def field_values(rows: Iterable[Row], key: str) -> list[float]:
    """One numeric field from each row, as floats."""
    return [float(row[key]) for row in rows]


def problem_days(rows: Iterable[Row], problem: str, date_key: str = "read_on") -> list[Any]:
    """Dates whose verdict named ``problem``, in row order."""
    return [row[date_key] for row in rows if problem in row["problems"]]


def compliance_fields(days: Sequence[Row]) -> dict[str, Any]:
    """The days / compliant-days / compliance-% triple summaries share."""
    compliant = sum(1 for day in days if day["compliant"])
    return {
        "days": len(days),
        "compliant_days": compliant,
        "compliance_pct": pct(compliant, len(days)),
    }


def monthly_groups(days: Iterable[Row], date_key: str = "read_on") -> list[tuple[str, list[Row]]]:
    """Rows grouped by calendar month, months in chronological order."""
    months: dict[str, list[Row]] = {}
    for day in days:
        months.setdefault(str(day[date_key])[:7], []).append(day)
    return sorted(months.items())


def rank_summaries(
    summaries: Sequence[Row], metric: str, *, higher_is_better: bool = True
) -> list[Row]:
    """Rank plant summaries by one metric; unmeasured plants go last.

    Ties break on plant code so the league table is stable between
    runs over the same data.
    """

    def key(summary: Row) -> tuple[bool, float, str]:
        value = summary[metric]
        signed = -(float(value) if value is not None else 0.0)
        if not higher_is_better:
            signed = -signed
        return (value is None, signed, str(summary["plant_code"]))

    return sorted(summaries, key=key)


def compare_plants(
    store: Store,
    since: str,
    until: str,
    summary_fn: SummaryFn,
    metric: str,
    best_key: str,
    *,
    higher_is_better: bool = True,
) -> dict[str, Any]:
    """League table of every plant over one shared period.

    ``best_key`` names the winning plant in the payload (for
    example ``best_compliance``); it is ``None`` when no plant has
    data, and the answer is partial when any plant is missing.
    """
    start, end = specs.require_date_range(since, until)
    summaries = [
        summary_fn(store, str(plant["code"]), start, end) for plant in plants.list_plants(store)
    ]
    ranked = rank_summaries(summaries, metric, higher_is_better=higher_is_better)
    measured = bool(ranked) and ranked[0][metric] is not None
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        best_key: ranked[0]["plant_code"] if measured else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def list_daily_verdicts(
    store: Store,
    table: str,
    verdict: Callable[[Row], Row],
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Plant-day readings with the module's verdict merged into each row."""
    rows = store.list_daily(table, plant_code, since, until)
    return [{**row, **verdict(row)} for row in rows]
