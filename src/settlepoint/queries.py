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
from typing import Any

from settlepoint import specs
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
