"""Monthly-trend shapes for the daily-reading modules.

The core aggregates and metric-field definitions live in
``ranking``; this module builds the month-by-month payloads on
top of them: resolving the plant or asset, grouping its daily
readings by month, and naming the best and worst months. Each
daily-reading module supplies only its listing function and its
per-month metric definitions.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

from settlepoint import plants, ranking
from settlepoint.store import Store

Row = dict[str, Any]


def monthly_trend(
    code_key: str, code: Any, days: Iterable[Row], metrics: Callable[[list[Row]], Row]
) -> dict[str, Any]:
    """Monthly trend payload shared by the daily-reading modules.

    Each module supplies only its per-month metric definitions;
    grouping, month/day keys and the partial flag (no measured
    months) are defined once.
    """
    entries = [
        {"month": month, "days": len(rows), **metrics(rows)}
        for month, rows in ranking.monthly_groups(days)
    ]
    return {code_key: code, "months": entries, "partial": not entries}


def plant_days(
    store: Store,
    plant_code: str,
    list_fn: Callable[[Store, str, str | None, str | None], list[Row]],
    since: str | None = None,
    until: str | None = None,
) -> tuple[Row, list[Row]]:
    """The canonical plant row plus its daily readings over a window.

    Summaries all start by resolving the plant code (refusing an
    unknown plant rather than reporting an empty period) and listing
    that plant's verdict-dressed days; the pair is returned together
    so the summary can stamp the canonical code it actually read.
    """
    plant = plants.get_plant(store, plant_code)
    return plant, list_fn(store, str(plant["code"]), since, until)


def plant_trend(
    store: Store,
    plant_code: str,
    list_fn: Callable[[Store, str], list[Row]],
    metrics: Callable[[list[Row]], Row],
) -> dict[str, Any]:
    """Monthly trend for one plant's daily readings.

    The plant resolution and trend payload are shared; each module
    supplies only its listing function and per-month metrics.
    """
    plant = plants.get_plant(store, plant_code)
    return monthly_trend("plant_code", plant["code"], list_fn(store, str(plant["code"])), metrics)


def plant_trend_metrics(
    store: Store,
    plant_code: str,
    list_fn: Callable[[Store, str], list[Row]],
    metrics: Sequence[ranking.Metric],
    *,
    compliance: bool = False,
) -> dict[str, Any]:
    """Plant monthly trend from declared :class:`ranking.Metric` rows."""
    return plant_trend(
        store,
        plant_code,
        list_fn,
        lambda rows: ranking.metric_fields(rows, metrics, compliance=compliance),
    )


def asset_trend(
    store: Store,
    code_key: str,
    get_fn: Callable[[Store, str], Row],
    list_fn: Callable[[Store, str], list[Row]],
    code: str,
    metrics: Sequence[ranking.Metric],
) -> dict[str, Any]:
    """Monthly trend for one asset's daily readings.

    The asset resolution (refusing an unknown code) and trend
    payload are shared; each module supplies its getter, listing
    function and declared metrics.
    """
    unit = get_fn(store, code)
    return monthly_trend(
        code_key,
        unit["code"],
        list_fn(store, str(unit["code"])),
        lambda rows: ranking.metric_fields(rows, metrics),
    )


def plant_monthly_rows(store: Store, plant_code: str, aggregate_sql: str) -> tuple[Row, list[Row]]:
    """One plant's monthly aggregate rows from a module's own SQL.

    The SQL is a literal in the calling module with one bound
    parameter for the canonical plant code; resolving the plant
    (refusing an unknown code rather than reporting no months)
    and running the aggregate are shared.
    """
    plant = plants.get_plant(store, plant_code)
    return plant, store.query_all(aggregate_sql, (plant["code"],))


def best_worst_months(
    months: Sequence[Row], metric: str, *, higher_is_better: bool = True
) -> dict[str, Any]:
    """Best and worst month names by one metric, unrated months aside.

    A month whose metric is ``None`` (no feed, no production) is
    not evidence for either extreme, so it cannot win or lose.
    Risk and grade metrics pass ``higher_is_better=False`` so the
    worst month is the highest value, not the lowest.
    """
    rated = [month for month in months if month[metric] is not None]
    pick_best = max if higher_is_better else min
    pick_worst = min if higher_is_better else max
    return {
        "best_month": pick_best(rated, key=lambda month: float(month[metric]))["month"]
        if rated
        else None,
        "worst_month": pick_worst(rated, key=lambda month: float(month[metric]))["month"]
        if rated
        else None,
        "partial": not months,
    }
