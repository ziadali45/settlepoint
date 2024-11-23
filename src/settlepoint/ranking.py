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
from dataclasses import dataclass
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


def optional_values(rows: Iterable[Row], key: str) -> list[float]:
    """Measured values of one nullable field, skipping unmeasured rows."""
    return [float(row[key]) for row in rows if row[key] is not None]


def optional_mean(rows: Iterable[Row], key: str, digits: int = 3) -> float | None:
    """Mean of a nullable field over the rows that measured it."""
    return mean(optional_values(rows, key), digits)


def optional_total(rows: Iterable[Row], key: str, digits: int = 2) -> float:
    """Sum of a nullable field over the rows that measured it."""
    return round(sum(optional_values(rows, key)), digits)


@dataclass(frozen=True)
class Metric:
    """One monthly-trend metric: output key, kind and source field.

    Kinds are the aggregations trend payloads repeat: ``total``,
    ``mean``, ``optional_mean`` and ``optional_total`` over one
    field, and ``pct_totals`` for a percentage of two field totals
    (electrical efficiency from electricity over fuel, say).
    ``digits`` defaults to each aggregation's own rounding.
    """

    key: str
    kind: str
    field: str
    digits: int | None = None
    other: str = ""


def metric_fields(rows: list[Row], metrics: Sequence[Metric], *, compliance: bool = False) -> Row:
    """Trend metric values for one month's rows, in declared order."""
    fields: Row = compliance_fields(rows) if compliance else {}
    for metric in metrics:
        if metric.kind == "total":
            fields[metric.key] = total(
                rows, metric.field, 2 if metric.digits is None else metric.digits
            )
        elif metric.kind == "mean":
            digits = 3 if metric.digits is None else metric.digits
            fields[metric.key] = mean(field_values(rows, metric.field), digits)
        elif metric.kind == "optional_mean":
            digits = 3 if metric.digits is None else metric.digits
            fields[metric.key] = optional_mean(rows, metric.field, digits)
        elif metric.kind == "optional_total":
            digits = 2 if metric.digits is None else metric.digits
            fields[metric.key] = optional_total(rows, metric.field, digits)
        elif metric.kind == "pct_totals":
            digits = 1 if metric.digits is None else metric.digits
            fields[metric.key] = pct(
                total(rows, metric.field, 6), total(rows, metric.other, 6), digits
            )
        else:
            raise ValueError(f"unknown metric kind {metric.kind!r}")
    return fields


def list_entity_readings(
    store: Store,
    entity_table: str,
    entity_label: str,
    readings_table: str,
    foreign_key: str,
    verdict: Callable[[Row, Row], Row],
    code: str,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """One asset's daily readings, newest first, verdict merged in.

    Asset modules (clarifiers, filters, thickeners and their
    successors) all store readings keyed by asset code and date;
    the lookup, date window and verdict merge live here once.
    Table and column names are module constants, never user input.
    """
    entity = store.fetch_code(entity_table, entity_label, code)
    rows = store.query_all(
        f"SELECT * FROM {readings_table} WHERE {foreign_key} = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (entity["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **verdict(entity, row)} for row in rows]


def hydraulic_capacity(
    store: Store,
    plant_code: str,
    peak_flow_m3d: float,
    list_fn: Callable[[Store, str], list[Row]],
    area_key: str,
    rate_key: str,
    count_key: str,
) -> dict[str, Any]:
    """Peak-flow headroom of a plant's in-service hydraulic assets.

    Capacity is area times design rate over a day, summed over
    in-service units only; standby plant is resilience, not
    duty capacity, so it is excluded on purpose.
    """
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    units = [unit for unit in list_fn(store, str(plant["code"])) if unit["status"] == "in_service"]
    capacity = sum(float(unit[area_key]) * float(unit[rate_key]) * 24.0 for unit in units)
    return {
        "plant_code": plant["code"],
        count_key: len(units),
        "hydraulic_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "covers_peak": capacity >= peak,
        "partial": not units,
    }


def list_plant_entities(
    store: Store,
    table: str,
    statuses: tuple[str, ...],
    get_fn: Callable[[Store, str], Row],
    plant_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    """Plant-owned assets filtered by plant/status, each fully dressed.

    The list shape every asset registry shares: filter rows by
    plant and status, then run each through the module's own
    getter so list and show can never disagree.
    """
    rows = store.list_plant_status(table, "plant_code, code", plant_code, status, statuses)
    return [get_fn(store, str(row["code"])) for row in rows]


def monthly_trend(
    code_key: str, code: Any, days: Iterable[Row], metrics: Callable[[list[Row]], Row]
) -> dict[str, Any]:
    """Monthly trend payload shared by the daily-reading modules.

    Each module supplies only its per-month metric definitions;
    grouping, month/day keys and the partial flag (no measured
    months) are defined once.
    """
    entries = [
        {"month": month, "days": len(rows), **metrics(rows)} for month, rows in monthly_groups(days)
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
    metrics: Sequence[Metric],
    *,
    compliance: bool = False,
) -> dict[str, Any]:
    """Plant monthly trend from declared :class:`Metric` rows."""
    return plant_trend(
        store, plant_code, list_fn, lambda rows: metric_fields(rows, metrics, compliance=compliance)
    )


def asset_trend(
    store: Store,
    code_key: str,
    get_fn: Callable[[Store, str], Row],
    list_fn: Callable[[Store, str], list[Row]],
    code: str,
    metrics: Sequence[Metric],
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
        lambda rows: metric_fields(rows, metrics),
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


def best_worst_months(months: Sequence[Row], metric: str) -> dict[str, Any]:
    """Best and worst month names by one metric, unrated months aside.

    A month whose metric is ``None`` (no feed, no production) is
    not evidence for either extreme, so it cannot win or lose.
    """
    rated = [month for month in months if month[metric] is not None]
    return {
        "best_month": max(rated, key=lambda month: float(month[metric]))["month"]
        if rated
        else None,
        "worst_month": min(rated, key=lambda month: float(month[metric]))["month"]
        if rated
        else None,
        "partial": not months,
    }


@dataclass(frozen=True)
class SqlColumn:
    """One dressed column of a SQL monthly aggregate row.

    ``round`` rounds one aggregate field; ``ratio`` divides one
    field by another (``None`` on a zero denominator); ``pct`` is
    the percentage form. Digester yield and recycled-water reuse
    are the same month shape with different columns.
    """

    key: str
    kind: str
    field: str
    digits: int
    other: str = ""


def monthly_sql_trend(
    store: Store, plant_code: str, aggregate_sql: str, metric: str, columns: Sequence[SqlColumn]
) -> dict[str, Any]:
    """Plant monthly trend from SQL aggregates, best/worst named.

    Plant resolution, month assembly, column dressing and the
    best/worst naming are shared; each module supplies its SQL
    literal (see :func:`plant_monthly_rows`) and column rows.
    """
    plant, rows = plant_monthly_rows(store, plant_code, aggregate_sql)
    months: list[Row] = []
    for row in rows:
        month: Row = {"month": row["month"], "days": int(row["days"])}
        for column in columns:
            value = float(row[column.field])
            if column.kind == "round":
                month[column.key] = round(value, column.digits)
            elif column.kind == "ratio":
                denominator = float(row[column.other])
                month[column.key] = (
                    round(value / denominator, column.digits) if denominator else None
                )
            elif column.kind == "pct":
                month[column.key] = pct(value, float(row[column.other]), column.digits)
            else:
                raise ValueError(f"unknown sql column kind {column.kind!r}")
        months.append(month)
    return {"plant_code": plant["code"], "months": months, **best_worst_months(months, metric)}


def due_list(
    items: Iterable[Row],
    *,
    skip_status: str,
    due_key: str,
    never_state: str,
    as_of: str | None = None,
    within_days: int = 30,
) -> dict[str, Any]:
    """Assets overdue or due soon, including never-done ones.

    Calibration and servicing share the shape: a missing due
    date is its own state (never done), a past date is overdue,
    and the horizon bounds how far ahead counts as due soon.
    """
    day = specs.as_of_day(as_of)
    horizon = specs.require_within_days(within_days)
    due: list[Row] = []
    for item in items:
        if item["status"] == skip_status:
            continue
        next_due = item[due_key]
        if next_due is None:
            due.append({**item, "due_state": never_state, "days_left": None})
            continue
        days_left = (specs.parse_date(str(next_due), due_key) - day).days
        if days_left <= horizon:
            due.append(
                {
                    **item,
                    "due_state": "overdue" if days_left < 0 else "due_soon",
                    "days_left": days_left,
                }
            )
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "due": due,
        "overdue": sum(1 for item in due if item["due_state"] != "due_soon"),
        "partial": False,
    }


@dataclass(frozen=True)
class DueShape:
    """One due-list shape: skipped status, due-date key, never state."""

    skip_status: str
    due_key: str
    never_state: str


def plant_due_list(
    store: Store,
    list_fn: Callable[[Store, str | None], list[Row]],
    shape: DueShape,
    plant_code: str | None = None,
    as_of: str | None = None,
    within_days: int = 30,
) -> dict[str, Any]:
    """Due list over one plant's assets, from a named shape."""
    return due_list(
        list_fn(store, plant_code),
        skip_status=shape.skip_status,
        due_key=shape.due_key,
        never_state=shape.never_state,
        as_of=as_of,
        within_days=within_days,
    )
