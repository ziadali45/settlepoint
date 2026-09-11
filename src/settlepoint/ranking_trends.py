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
