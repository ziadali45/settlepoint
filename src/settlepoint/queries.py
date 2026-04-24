"""Shared list-query shapes for code-keyed and dated records.

Domain modules keep their own SQL as literals, because the columns,
joins and ordering are theirs; what repeats is the parameter shape
around that SQL: an optional code or plant filter expanded to the
``(? IS NULL OR column = ?)`` pair, an optional date window, a
status choice validated against the module's enumeration, and a
verdict merged into each returned row. Those shapes live here once
so validation order and error codes cannot drift between modules.

Identifiers are never caller input: table and column names are
module constants, and where a helper takes them they are checked by
``Store.list_rows`` against the schema allowlists before use. Every
value stays a bound parameter.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import not_found
from settlepoint.store import Store

Row = dict[str, Any]
Verdict = Callable[[Row], Row]


def dated_rows(
    store: Store,
    sql: str,
    filters: Sequence[str | None],
    since: str | None,
    until: str | None,
    verdict: Verdict | None = None,
) -> list[Row]:
    """Rows for a dated list query with optional equality filters.

    ``sql`` is a literal in the calling module whose placeholders
    are, in order, one ``(? IS NULL OR column = ?)`` pair per entry
    in ``filters`` (already validated by the caller, ``None`` for
    no constraint) and then the optional since/until window pair.
    The window is validated here, after the caller's filters, so
    error precedence matches the longhand form. ``verdict`` fields
    are merged into each row when given.
    """
    params: list[str | None] = []
    for value in filters:
        params.extend((value, value))
    params.extend(specs.optional_date_range(since, until))
    rows = store.query_all(sql, params)
    if verdict is None:
        return rows
    return [{**row, **verdict(row)} for row in rows]


def code_dated_rows(
    store: Store,
    sql: str,
    code: str | None,
    field: str,
    since: str | None,
    until: str | None,
    verdict: Verdict | None = None,
) -> list[Row]:
    """Dated rows optionally filtered by one parent code.

    The code is validated (blank means no filter) before the date
    window, matching the order the fuel and tank record lists used
    when written out longhand.
    """
    return dated_rows(store, sql, [specs.optional_code(code, field)], since, until, verdict)


def plant_dated_rows(
    store: Store,
    sql: str,
    plant_code: str | None,
    since: str | None,
    until: str | None,
    extra_filters: Sequence[str | None] = (),
) -> list[Row]:
    """Dated rows optionally filtered by plant, then extra filters.

    The plant code is validated before the date window; extra
    filters (a haulier name, say) are raw optional values bound
    as-is between the plant pair and the window pair in ``sql``.
    """
    plant = specs.optional_code(plant_code, "plant")
    return dated_rows(store, sql, [plant, *extra_filters], since, until)


def _paired_rows(store: Store, sql: str, values: Sequence[str | None]) -> list[Row]:
    """Rows for already-validated optional filters, each bound twice.

    Every filter in ``values`` matches one ``(? IS NULL OR column
    = ?)`` pair in ``sql``, in order; validation stays with the
    caller because the lists below each validate in the order
    their longhand forms did.
    """
    params: list[str | None] = []
    for value in values:
        params.extend((value, value))
    return store.query_all(sql, params)


def plant_status_rows(
    store: Store, sql: str, plant_code: str | None, status: str | None, statuses: tuple[str, ...]
) -> list[Row]:
    """Rows filtered by optional plant and status, in SQL order.

    ``sql`` is a calling-module literal ending in the plant/status
    placeholder pairs and its own ``ORDER BY``. Status is validated
    before the plant code, as the catchment and sludge-batch lists
    did longhand, so a doubly-invalid call fails the same way.
    """
    wanted = specs.optional_choice(status, statuses, "status")
    plant = specs.optional_code(plant_code, "plant")
    return _paired_rows(store, sql, (plant, wanted))


def parent_plant_status_rows(
    store: Store,
    sql: str,
    parent_code: str | None,
    parent_field: str,
    plant_code: str | None,
    status: str | None,
    statuses: tuple[str, ...],
) -> list[Row]:
    """Rows filtered by optional parent, plant and status.

    Child registries reached through a parent asset (campaigns
    and tide windows through their outfall) share this shape:
    ``sql`` is a calling-module literal with parent, plant and
    status placeholder pairs in that order, then its own
    ``ORDER BY``. Filters validate parent, plant, then status,
    matching the longhand lists this replaces.
    """
    parent = specs.optional_code(parent_code, parent_field)
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, statuses, "status")
    return _paired_rows(store, sql, (parent, plant, wanted))


@dataclass(frozen=True)
class ParentPlantList:
    """One dressed parent/plant/status list, declared by its module.

    ``sql`` is a calling-module literal with parent, plant and
    status placeholder pairs in that order, then its own
    ``ORDER BY``; ``parent_field`` names the parent filter in
    validation errors and ``statuses`` is the module's lifecycle.
    """

    sql: str
    parent_field: str
    statuses: tuple[str, ...]


def dressed_parent_plant_rows(
    store: Store,
    shape: ParentPlantList,
    parent_code: str | None,
    plant_code: str | None,
    status: str | None,
    dress: Callable[[Row], Row],
) -> list[Row]:
    """Parent/plant/status rows with each row dressed by its module.

    The outfall child lists (campaigns, tide windows) share the
    filter shape of :func:`parent_plant_status_rows` and differ
    only in how a row is dressed; the dressing stays in the
    calling module, the fetch-and-dress sequence lives here.
    """
    rows = parent_plant_status_rows(
        store, shape.sql, parent_code, shape.parent_field, plant_code, status, shape.statuses
    )
    return [dress(row) for row in rows]


def code_choice_rows(
    store: Store,
    sql: str,
    code: str | None,
    code_field: str,
    value: str | None,
    choices: tuple[str, ...],
    value_field: str,
) -> list[Row]:
    """Rows filtered by optional parent code and choice, in SQL order.

    Permit-term children (forecast runs by status, verifications
    by verdict) share this shape: ``sql`` is a calling-module
    literal with code then choice placeholder pairs and its own
    ``ORDER BY``. The code validates before the choice, matching
    the longhand lists this replaces.
    """
    parent = specs.optional_code(code, code_field)
    wanted = specs.optional_choice(value, choices, value_field)
    return _paired_rows(store, sql, (parent, wanted))


def code_row(store: Store, sql: str, label: str, code: str) -> Row:
    """One row by code from a dressed-up select, or ``not_found``.

    For getters whose select adds computed columns to the base row
    (catchment asset counts, sludge dry tonnes), where
    ``Store.fetch_code`` cannot supply the extra columns. ``sql``
    is a calling-module literal with one placeholder for the code.
    """
    checked = specs.require_code(code)
    row = store.query_one(sql, (checked,))
    if row is None:
        raise not_found(label, checked)
    return row


@dataclass(frozen=True)
class ChoiceList:
    """One plant/status list plus its extra choice filter.

    Alarms by severity, complaints by source, assets by criticality
    and work orders by priority are the same list shape; each module
    names its shape once as a constant. ``table``, ``order_by`` and
    ``column`` are module constants checked by ``Store.list_rows``
    against the schema allowlists before use.
    """

    table: str
    order_by: str
    statuses: tuple[str, ...]
    column: str
    choices: tuple[str, ...]


def plant_choice_rows(
    store: Store, shape: ChoiceList, plant_code: str | None, status: str | None, value: str | None
) -> list[Row]:
    """Rows for a :class:`ChoiceList`, values validated and bound."""
    filters = specs.code_status_filters("plant_code", plant_code, "plant", status, shape.statuses)
    filters[shape.column] = specs.optional_choice(value, shape.choices, shape.column)
    return store.list_rows(shape.table, shape.order_by, filters)


def plant_monthly_trend(
    store: Store,
    plant_code: str,
    sql: str,
    dress: Callable[[Row], Row],
    total: tuple[str, str] | None = None,
) -> Row:
    """Monthly trend payload for one plant from a module SQL literal.

    The SQL selects ``month`` plus the module's aggregates for the
    bound plant code, grouped and ordered by month; ``dress``
    converts each aggregate row. ``total`` optionally names a
    payload key and the dressed month field summed into it.
    """
    plant = plants.get_plant(store, plant_code)
    months = [dress(row) for row in store.query_all(sql, (plant["code"],))]
    result: Row = {"plant_code": plant["code"], "months": months, "partial": not months}
    if total is not None:
        key, field = total
        result[key] = sum(int(month[field]) for month in months)
    return result
