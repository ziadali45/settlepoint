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

from settlepoint import entities, queries, ranking, rehab_candidates, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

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


def active_scheme_for_pipe(store: Store, pipe_code: str) -> Row | None:
    """The non-terminal scheme already covering a pipe, if any."""
    placeholders = ", ".join("?" for _ in TERMINAL_STATUSES)
    return store.query_one(
        f"SELECT code, status FROM rehab_schemes WHERE pipe_code = ?"
        f" AND status NOT IN ({placeholders}) ORDER BY created_at, code LIMIT 1",
        (pipe_code, *TERMINAL_STATUSES),
    )


def create_scheme(
    store: Store,
    actor: str | None,
    code: str,
    candidate_code: str,
    *,
    programme_code: str | None = None,
    method: str | None = None,
    rationale: str = "",
) -> Row:
    """Raise a proposed scheme from a scored candidate.

    One live scheme per pipe: a second proposal while work is
    already proposed, approved, scheduled or delivered would
    double-count the same length in two programmes.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    chosen = specs.require_choice(method, rehab_candidates.METHODS, "method") if method else None
    with store.transaction():
        candidate = rehab_candidates.get_candidate(store, candidate_code)
        programme = None
        if programme_code:
            programme = store.fetch_code("rehab_programmes", "rehab programme", programme_code)
            if programme["catchment_code"] != candidate["catchment_code"]:
                raise conflict("candidate belongs to a different catchment than the programme")
        existing = active_scheme_for_pipe(store, str(candidate["pipe_code"]))
        if existing is not None:
            raise conflict(
                f"pipe {candidate['pipe_code']} already has live scheme {existing['code']}"
            )
        if store.exists("rehab_schemes", code):
            raise duplicate("rehab scheme", code)
        used_method = chosen or str(candidate["recommended_method"])
        now = specs.format_datetime(specs.now_utc())
        store.insert_row(
            "rehab_schemes",
            {
                "code": code,
                "programme_code": programme["code"] if programme else None,
                "candidate_code": candidate["code"],
                "pipe_code": candidate["pipe_code"],
                "method": used_method,
                "status": "proposed",
                "priority_score": candidate["score"],
                "estimated_cost_cents": rehab_candidates.estimate_cost_cents(
                    used_method, int(candidate["diameter_mm"]), float(candidate["length_m"])
                ),
                "pre_condition_grade": candidate["condition_grade"],
                "rationale": specs.optional_text(rationale, "rationale"),
                "created_at": now,
                "updated_at": now,
            },
        )
        store.audit(actor, "create", "rehab_scheme", code, f"candidate={candidate['code']}")
    return get_scheme(store, code)


def _insert_option(
    store: Store,
    scheme: Row,
    method: str,
    estimated_cost_cents: int,
    design_life_years: int,
    capacity_change_pct: float,
    disruption: int,
    rationale: str,
) -> None:
    store.insert_reading(
        "rehab_method_options",
        {
            "scheme_code": scheme["code"],
            "method": method,
            "estimated_cost_cents": estimated_cost_cents,
            "design_life_years": design_life_years,
            "capacity_change_pct": capacity_change_pct,
            "disruption": disruption,
            "selected": 0,
            "rationale": rationale,
            "created_at": specs.format_datetime(specs.now_utc()),
        },
    )


def seed_options(store: Store, actor: str | None, scheme_code: str) -> list[Row]:
    """Cost all three methods for a scheme from stated profiles.

    Seeding is refused once any option exists, so a refresh can
    never silently overwrite an engineer's priced options.
    """
    actor = require_actor(actor)
    with store.transaction():
        scheme = get_scheme(store, scheme_code)
        if scheme["status"] in TERMINAL_STATUSES:
            raise conflict(f"scheme {scheme['code']} is {scheme['status']}")
        if list_options(store, str(scheme["code"])):
            raise conflict(f"scheme {scheme['code']} already has method options")
        for method in rehab_candidates.METHODS:
            profile = rehab_candidates.METHOD_PROFILES[method]
            _insert_option(
                store,
                scheme,
                method,
                rehab_candidates.estimate_cost_cents(
                    method, int(scheme["diameter_mm"]), float(scheme["length_m"])
                ),
                int(profile["design_life_years"]),
                float(profile["capacity_change_pct"]),
                int(profile["disruption"]),
                "seeded from stated method profile",
            )
        store.audit(actor, "options", "rehab_scheme", str(scheme["code"]), "seeded")
    return list_options(store, str(scheme["code"]))


def add_option(
    store: Store,
    actor: str | None,
    scheme_code: str,
    method: str,
    estimated_cost: str,
    design_life_years: int,
    *,
    capacity_change_pct: float = 0.0,
    disruption: int = 3,
    rationale: str = "",
) -> list[Row]:
    """Record one priced method option; one row per method."""
    actor = require_actor(actor)
    chosen = specs.require_choice(method, rehab_candidates.METHODS, "method")
    cost_cents = specs.parse_money_cents(estimated_cost, "estimated_cost")
    life = specs.require_whole(design_life_years, "design_life_years", 1, 200)
    capacity = specs.require_finite(capacity_change_pct, "capacity_change_pct")
    if capacity < -90 or capacity > 500:
        raise invalid("capacity_change_pct", "must be between -90 and 500")
    disruption_grade = specs.require_condition_grade(disruption, "disruption")
    with store.transaction():
        scheme = get_scheme(store, scheme_code)
        if scheme["status"] in TERMINAL_STATUSES:
            raise conflict(f"scheme {scheme['code']} is {scheme['status']}")
        if any(option["method"] == chosen for option in list_options(store, str(scheme["code"]))):
            raise conflict(f"scheme {scheme['code']} already has a {chosen} option")
        _insert_option(
            store,
            scheme,
            chosen,
            cost_cents,
            life,
            capacity,
            disruption_grade,
            specs.optional_text(rationale, "rationale"),
        )
        store.audit(actor, "option", "rehab_scheme", str(scheme["code"]), chosen)
    return list_options(store, str(scheme["code"]))


def select_option(store: Store, actor: str | None, scheme_code: str, method: str) -> Row:
    """Select the method; the scheme reprices to that option.

    Selection is a proposed-stage decision: once approved, the
    method and estimate are what the budget was committed
    against, so changing either needs a new scheme.
    """
    actor = require_actor(actor)
    chosen = specs.require_choice(method, rehab_candidates.METHODS, "method")
    with store.transaction():
        scheme = get_scheme(store, scheme_code)
        if scheme["status"] != "proposed":
            raise conflict("method can only be selected while the scheme is proposed")
        options = list_options(store, str(scheme["code"]))
        selected = next((o for o in options if o["method"] == chosen), None)
        if selected is None:
            raise conflict(f"scheme {scheme['code']} has no {chosen} option to select")
        store.execute(
            "UPDATE rehab_method_options SET selected = 0 WHERE scheme_code = ?", (scheme["code"],)
        )
        store.execute(
            "UPDATE rehab_method_options SET selected = 1 WHERE scheme_code = ? AND method = ?",
            (scheme["code"], chosen),
        )
        store.execute(
            "UPDATE rehab_schemes SET method = ?, estimated_cost_cents = ?, updated_at = ?"
            " WHERE code = ?",
            (
                chosen,
                int(selected["estimated_cost_cents"]),
                specs.format_datetime(specs.now_utc()),
                scheme["code"],
            ),
        )
        store.audit(actor, "select", "rehab_scheme", str(scheme["code"]), chosen)
    return get_scheme(store, str(scheme["code"]))


def set_scheme_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    planned_start_on: str | None = None,
    planned_end_on: str | None = None,
    delivered_on: str | None = None,
    actual_cost: str | None = None,
) -> Row:
    """Move a scheme through its lifecycle, gating each stage.

    Approval requires a selected method option; scheduling
    requires planned dates inside any programme window; delivery
    requires the delivered date (not before the planned start)
    and the actual cost; verification requires a passing
    post-rehab verification recorded against the scheme, and
    stamps ``verified_on`` from that record.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, SCHEME_STATUSES, "status")
    start = specs.parse_date(planned_start_on, "planned_start_on") if planned_start_on else None
    end = specs.parse_date(planned_end_on, "planned_end_on") if planned_end_on else None
    if start and end and end < start:
        raise invalid("planned_end_on", "must not precede planned_start_on")
    delivered = specs.parse_date(delivered_on, "delivered_on") if delivered_on else None
    actual_cents = (
        specs.parse_money_cents(actual_cost, "actual_cost") if actual_cost is not None else None
    )
    with store.transaction():
        scheme = get_scheme(store, code)
        specs.require_transition("rehab scheme", SCHEME_TRANSITIONS, str(scheme["status"]), target)
        updates: dict[str, Any] = {"status": target}
        if target == "approved" and scheme["selected_method"] is None:
            raise conflict("approval needs a selected method option")
        if target == "scheduled":
            if start is None or end is None:
                raise invalid("planned_start_on", "scheduling needs planned start and end dates")
            if scheme["programme_code"]:
                programme = store.fetch_code(
                    "rehab_programmes", "rehab programme", str(scheme["programme_code"])
                )
                if start.isoformat() < str(programme["starts_on"]) or end.isoformat() > str(
                    programme["ends_on"]
                ):
                    raise conflict("planned dates fall outside the programme window")
            updates["planned_start_on"] = start.isoformat()
            updates["planned_end_on"] = end.isoformat()
        if target == "delivered":
            if delivered is None:
                raise invalid("delivered_on", "delivery needs a delivered date")
            if actual_cents is None:
                raise invalid("actual_cost", "delivery needs the actual cost")
            if scheme["planned_start_on"] and delivered.isoformat() < str(
                scheme["planned_start_on"]
            ):
                raise invalid("delivered_on", "must not precede the planned start")
            updates["delivered_on"] = delivered.isoformat()
            updates["actual_cost_cents"] = actual_cents
        if target == "verified":
            passing = store.query_one(
                "SELECT verified_on FROM rehab_verifications"
                " WHERE scheme_code = ? AND passed = 1"
                " ORDER BY verified_on DESC, code DESC LIMIT 1",
                (scheme["code"],),
            )
            if passing is None:
                raise conflict("verification needs a passing post-rehab condition record")
            updates["verified_on"] = passing["verified_on"]
        assignments = ", ".join(f"{column} = ?" for column in updates)
        store.execute(
            f"UPDATE rehab_schemes SET {assignments}, updated_at = ? WHERE code = ?",
            (*updates.values(), specs.format_datetime(specs.now_utc()), scheme["code"]),
        )
        store.audit(actor, "status", "rehab_scheme", str(scheme["code"]), target)
    return get_scheme(store, str(scheme["code"]))


def scheme_summary(store: Store, catchment_code: str | None = None) -> Row:
    """Scheme counts, length and spend by lifecycle stage."""
    schemes = list_schemes(store, catchment_code=catchment_code)
    by_status: dict[str, int] = {}
    length_by_status: dict[str, float] = {}
    for scheme in schemes:
        stage = str(scheme["status"])
        by_status[stage] = by_status.get(stage, 0) + 1
        length_by_status[stage] = length_by_status.get(stage, 0.0) + float(scheme["length_m"])
    live = [s for s in schemes if s["status"] not in TERMINAL_STATUSES]
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "schemes": len(schemes),
        "by_status": by_status,
        "length_m_by_status": {k: round(v, 1) for k, v in sorted(length_by_status.items())},
        "live_estimated_cost_cents": sum(int(s["estimated_cost_cents"]) for s in live),
        "delivered_actual_cost_cents": sum(
            int(s["actual_cost_cents"]) for s in schemes if s["actual_cost_cents"] is not None
        ),
        "without_selected_option": [s["code"] for s in live if s["selected_method"] is None],
        "partial": not schemes or any(s["selected_method"] is None for s in live),
    }
