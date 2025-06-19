"""Plant-asset listing, latest-reading and due-list shapes.

Asset registries (clarifiers, filters, grease traps and their
successors) all answer the same questions: list the plant's assets
dressed with their latest reading, show one asset the same way,
list one asset's readings, and name what is due. Those shapes live
here once; each module keeps only its own dressing rules.

Listing is set-based: the latest row per asset is picked in SQL
with a window function, one query per declared latest source, so
listing N assets costs O(1) queries instead of one fetch per row.
Show and list share the module's dressing function, so the two can
never disagree about an asset's fields.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from settlepoint import specs
from settlepoint.plants import get_plant
from settlepoint.store import Store

Row = dict[str, Any]
Latest = dict[str, Row | None]
DressFn = Callable[[Row, Latest], Row]

_IDENTIFIER = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True)
class LatestSpec:
    """One latest-row source for an asset registry.

    ``key`` names the row in the dressing map, ``table`` and
    ``foreign_key`` locate it, and ``order_by`` lists the columns
    that decide "latest", newest first. All identifiers are module
    literals in the calling registry, never user input; they are
    still validated before reaching SQL text.
    """

    key: str
    table: str
    foreign_key: str
    order_by: tuple[str, ...]


def _identifier(name: str) -> str:
    if not _IDENTIFIER.match(name):
        raise ValueError(f"invalid SQL identifier {name!r}")
    return name


def latest_rows(
    store: Store, latest: Sequence[LatestSpec], codes: Sequence[str]
) -> dict[str, Latest]:
    """Latest row per asset per source, one query per source.

    Returns a map from asset code to a map from spec key to the
    winning row (``None`` when the asset has no such row). Asset
    codes travel as one bound JSON parameter; only validated
    identifiers are interpolated.
    """
    result: dict[str, Latest] = {code: {spec.key: None for spec in latest} for code in codes}
    if not codes:
        return result
    bound = json.dumps(list(codes))
    for spec in latest:
        table = _identifier(spec.table)
        foreign_key = _identifier(spec.foreign_key)
        ordering = ", ".join(f"{_identifier(column)} DESC" for column in spec.order_by)
        rows = store.query_all(
            "SELECT * FROM ("
            f"SELECT *, ROW_NUMBER() OVER (PARTITION BY {foreign_key}"
            f" ORDER BY {ordering}) AS _latest_rank FROM {table}"
            f" WHERE {foreign_key} IN (SELECT value FROM json_each(?))"
            ") WHERE _latest_rank = 1",
            (bound,),
        )
        for row in rows:
            row.pop("_latest_rank")
            result[str(row[foreign_key])][spec.key] = row
    return result


def dress_entity(store: Store, row: Row, latest: Sequence[LatestSpec], dress: DressFn) -> Row:
    """One asset dressed with its latest rows; the show-path twin of listing."""
    code = str(row["code"])
    return dress(row, latest_rows(store, latest, [code])[code])


def dress_latest_reading(
    row: Row, latest: Latest, value_key: str, value: Callable[[Row, Row], Any]
) -> Row:
    """Asset dressed with its latest reading date and one derived value.

    Registries whose show view is exactly that pair (clarifiers,
    membranes, primary tanks, thickeners) share this shape; the
    module supplies only which value the latest reading yields.
    """
    reading = latest["reading"]
    return {
        **row,
        "latest_read_on": reading["read_on"] if reading else None,
        value_key: value(row, reading) if reading else None,
    }


def list_plant_entities(
    store: Store,
    table: str,
    statuses: tuple[str, ...],
    dress: DressFn,
    latest: Sequence[LatestSpec] = (),
    plant_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    """Plant-owned assets filtered by plant/status, each fully dressed.

    Rows are fetched once, latest rows are batched per source, and
    each row goes through the module's own dressing function so
    list and show can never disagree.
    """
    rows = store.list_plant_status(table, "plant_code, code", plant_code, status, statuses)
    batched = latest_rows(store, latest, [str(row["code"]) for row in rows])
    return [dress(row, batched[str(row["code"])]) for row in rows]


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
    plant = get_plant(store, plant_code)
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

    A missing due date is its own state (never done), a past
    date is overdue, and the horizon bounds due soon.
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
            state = "overdue" if days_left < 0 else "due_soon"
            due.append({**item, "due_state": state, "days_left": days_left})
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
