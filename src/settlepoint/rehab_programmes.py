"""Prioritised rehabilitation programmes under a budget envelope.

A programme is one catchment, one budget year and one envelope.
Generation walks the latest candidate per pipe in score order
and raises a proposed scheme for each candidate that clears
the programme's minimum score and fits the remaining envelope;
a candidate that does not fit is deferred by name, not dropped,
and cheaper lower-ranked candidates may still be taken.
Candidates below the threshold and pipes already covered by a
live scheme are likewise named with their reason, so the whole
decision -- taken, deferred, excluded -- is in one payload.
Generation is once-only: re-running it would raise duplicate
schemes against the same envelope.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, network, queries, ranking, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PROGRAMME_STATUSES = ("draft", "approved", "active", "complete", "cancelled")
PROGRAMME_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("approved", "cancelled"),
    "approved": ("active", "cancelled"),
    "active": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
PROGRAMME_REGISTRY = entities.Registry("rehab_programmes", "rehab programme", "rehab_programme")
_PROGRAMME_SELECT = (
    "SELECT pr.*, ct.plant_code,"
    " (SELECT COUNT(*) FROM rehab_schemes s WHERE s.programme_code = pr.code)"
    " AS schemes,"
    " (SELECT COALESCE(SUM(s.estimated_cost_cents), 0) FROM rehab_schemes s"
    "  WHERE s.programme_code = pr.code AND s.status NOT IN ('rejected', 'cancelled'))"
    " AS committed_cents,"
    " (SELECT COALESCE(SUM(s.actual_cost_cents), 0) FROM rehab_schemes s"
    "  WHERE s.programme_code = pr.code) AS actual_cents"
    " FROM rehab_programmes pr JOIN catchments ct ON ct.code = pr.catchment_code"
)


def _dress_programme(row: Row) -> Row:
    budget = int(row["budget_cents"])
    committed = int(row["committed_cents"])
    row["budget"] = specs.format_money(budget)
    row["committed"] = specs.format_money(committed)
    row["remaining_cents"] = budget - committed
    row["remaining"] = specs.format_money(budget - committed)
    row["envelope_used_pct"] = ranking.pct(committed, budget)
    row["over_envelope"] = committed > budget
    row["partial"] = row["generated_on"] is None and row["status"] not in ("complete", "cancelled")
    return row


def get_programme(store: Store, code: str) -> Row:
    row = queries.code_row(store, _PROGRAMME_SELECT + " WHERE pr.code = ?", "rehab programme", code)
    return _dress_programme(row)


def list_programmes(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, PROGRAMME_STATUSES, "status")
    rows = store.query_all(
        _PROGRAMME_SELECT
        + " WHERE (? IS NULL OR pr.catchment_code = ?) AND (? IS NULL OR pr.status = ?)"
        " ORDER BY pr.budget_year, pr.catchment_code, pr.code",
        (catchment, catchment, wanted, wanted),
    )
    return [_dress_programme(row) for row in rows]


def _refuse_decommissioned(catchment: Row) -> None:
    if catchment["status"] == "decommissioned":
        raise conflict(f"catchment {catchment['code']} is decommissioned")


def create_programme(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    programme_name: str,
    programme_budget_year: int,
    programme_budget: str,
    programme_starts_on: str,
    programme_ends_on: str,
    *,
    programme_min_score: float = 30.0,
) -> Row:
    """Open a draft programme with its budget envelope."""
    starts = specs.parse_date(programme_starts_on, "starts_on")
    ends = specs.parse_date(programme_ends_on, "ends_on")
    if ends < starts:
        raise invalid("ends_on", "must not precede starts_on")
    min_score = specs.require_non_negative(programme_min_score, "min_score")
    if min_score > 100:
        raise invalid("min_score", "must not exceed 100")
    values = {
        "name": specs.require_text(programme_name, "name"),
        "budget_year": specs.require_whole(programme_budget_year, "budget_year", 2000, 2100),
        "budget_cents": specs.parse_money_cents(programme_budget, "budget"),
        "starts_on": starts.isoformat(),
        "ends_on": ends.isoformat(),
        "min_score": min_score,
        "status": "draft",
    }
    return entities.create_child_entity(
        store,
        require_actor(actor),
        PROGRAMME_REGISTRY,
        specs.require_code(code),
        network.get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_programme,
        audit_prefix="catchment",
        check=_refuse_decommissioned,
    )
