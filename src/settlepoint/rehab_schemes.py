"""Rehabilitation schemes: method selection and delivery lifecycle.

A scheme turns one scored candidate into deliverable work. Its
method is chosen from recorded options -- patch, lining and
replacement each costed with design life, bore change and
disruption -- not asserted in a free-text field, and selecting
an option reprices the scheme. The lifecycle is one-way:
proposed, approved, scheduled, delivered, verified, with
rejection and cancellation as exits. Approval needs a selected
option, scheduling needs planned dates, delivery needs an
actual cost and date, and verification needs a passing
post-rehab condition record from ``rehab_benefits``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, queries, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]
SCHEME_STATUSES = (
    "proposed",
    "approved",
    "scheduled",
    "delivered",
    "verified",
    "rejected",
    "cancelled",
)
SCHEME_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "proposed": ("approved", "rejected", "cancelled"),
    "approved": ("scheduled", "cancelled"),
    "scheduled": ("delivered", "cancelled"),
    "delivered": ("verified",),
    "verified": (),
    "rejected": (),
    "cancelled": (),
}
TERMINAL_STATUSES = ("verified", "rejected", "cancelled")
SCHEME_REGISTRY = entities.Registry("rehab_schemes", "rehab scheme", "rehab_scheme")
_SCHEME_SELECT = (
    "SELECT s.*, p.catchment_code, p.diameter_mm, p.length_m, p.material,"
    " c.score AS candidate_score, c.band AS candidate_band,"
    " c.infiltration_l_s AS candidate_infiltration_l_s"
    " FROM rehab_schemes s JOIN pipe_segments p ON p.code = s.pipe_code"
    " JOIN rehab_candidates c ON c.code = s.candidate_code"
)


def list_options(store: Store, scheme_code: str) -> list[Row]:
    """Method options for a scheme, cheapest whole-life first."""
    scheme = store.fetch_code("rehab_schemes", "rehab scheme", scheme_code)
    rows = store.query_all(
        "SELECT * FROM rehab_method_options WHERE scheme_code = ? ORDER BY method",
        (scheme["code"],),
    )
    for row in rows:
        row["selected"] = bool(row["selected"])
        row["estimated_cost"] = specs.format_money(int(row["estimated_cost_cents"]))
        # Whole-life comparison: cost spread over design life, so a
        # cheap short-lived patch is not compared like-for-like
        # with a century of replacement.
        row["cost_per_life_year_cents"] = round(
            int(row["estimated_cost_cents"]) / int(row["design_life_years"])
        )
    rows.sort(key=lambda r: (int(r["cost_per_life_year_cents"]), str(r["method"])))
    return rows


def _dress_scheme(store: Store, row: Row) -> Row:
    options = list_options(store, str(row["code"]))
    row["options"] = len(options)
    row["selected_method"] = next(
        (str(option["method"]) for option in options if option["selected"]), None
    )
    row["estimated_cost"] = specs.format_money(int(row["estimated_cost_cents"]))
    actual = row["actual_cost_cents"]
    row["actual_cost"] = specs.format_money(int(actual)) if actual is not None else None
    row["cost_variance_pct"] = (
        ranking.pct(
            int(actual) - int(row["estimated_cost_cents"]), int(row["estimated_cost_cents"])
        )
        if actual is not None and int(row["estimated_cost_cents"])
        else None
    )
    row["partial"] = row["selected_method"] is None and row["status"] not in TERMINAL_STATUSES
    return row


def get_scheme(store: Store, code: str) -> Row:
    row = queries.code_row(store, _SCHEME_SELECT + " WHERE s.code = ?", "rehab scheme", code)
    return _dress_scheme(store, row)


def list_schemes(
    store: Store,
    programme_code: str | None = None,
    catchment_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    programme = specs.optional_code(programme_code, "programme")
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, SCHEME_STATUSES, "status")
    rows = store.query_all(
        _SCHEME_SELECT + " WHERE (? IS NULL OR s.programme_code = ?)"
        " AND (? IS NULL OR p.catchment_code = ?) AND (? IS NULL OR s.status = ?)"
        " ORDER BY s.priority_score DESC, s.pipe_code, s.code",
        (programme, programme, catchment, catchment, wanted, wanted),
    )
    return [_dress_scheme(store, row) for row in rows]
