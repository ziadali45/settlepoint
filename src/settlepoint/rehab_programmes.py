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

from settlepoint import entities, network, queries, ranking, rehab_candidates, rehab_schemes, specs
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


def generate_programme(store: Store, actor: str | None, code: str, generated_on: str) -> Row:
    """Raise proposed schemes for candidates that fit the envelope.

    Candidates are taken in score order; each selected candidate
    becomes a scheme coded ``<programme>-<pipe>`` with its method
    options seeded and the recommended method selected, so the
    programme is approvable as generated. Deferred and excluded
    candidates are returned with reasons and raise nothing.
    """
    actor = require_actor(actor)
    day = specs.parse_date(generated_on, "generated_on")
    selected: list[Row] = []
    deferred: list[Row] = []
    excluded: list[Row] = []
    with store.transaction():
        programme = get_programme(store, code)
        if programme["status"] != "draft":
            raise conflict("only a draft programme can be generated")
        if programme["generated_on"] is not None:
            raise conflict(f"programme {programme['code']} was already generated")
        if not str(programme["starts_on"]) <= day.isoformat() <= str(programme["ends_on"]):
            raise invalid("generated_on", "outside the programme window")
        remaining = int(programme["budget_cents"])
        candidates = rehab_candidates.latest_candidates(store, str(programme["catchment_code"]))
        for candidate in candidates:
            entry = {
                "candidate_code": candidate["code"],
                "pipe_code": candidate["pipe_code"],
                "score": candidate["score"],
                "band": candidate["band"],
                "method": candidate["recommended_method"],
                "estimated_cost_cents": candidate["estimated_cost_cents"],
            }
            if float(candidate["score"]) < float(programme["min_score"]):
                excluded.append({**entry, "reason": "below_min_score"})
                continue
            live = rehab_schemes.active_scheme_for_pipe(store, str(candidate["pipe_code"]))
            if live is not None:
                excluded.append({**entry, "reason": f"live_scheme:{live['code']}"})
                continue
            if int(candidate["estimated_cost_cents"]) > remaining:
                deferred.append({**entry, "reason": "over_remaining_envelope"})
                continue
            scheme_code = f"{programme['code']}-{candidate['pipe_code']}"[:64]
            scheme = rehab_schemes.create_scheme(
                store,
                actor,
                scheme_code,
                str(candidate["code"]),
                programme_code=str(programme["code"]),
                rationale=f"generated at score {candidate['score']}",
            )
            rehab_schemes.seed_options(store, actor, scheme_code)
            rehab_schemes.select_option(
                store, actor, scheme_code, str(candidate["recommended_method"])
            )
            remaining -= int(scheme["estimated_cost_cents"])
            selected.append({**entry, "scheme_code": scheme_code})
        store.execute(
            "UPDATE rehab_programmes SET generated_on = ? WHERE code = ?",
            (day.isoformat(), programme["code"]),
        )
        store.audit(
            actor,
            "generate",
            "rehab_programme",
            str(programme["code"]),
            f"selected={len(selected)} deferred={len(deferred)}",
        )
    refreshed = get_programme(store, str(programme["code"]))
    return {
        **refreshed,
        "selected": selected,
        "deferred": deferred,
        "excluded": excluded,
        "selected_count": len(selected),
        "deferred_count": len(deferred),
        "excluded_count": len(excluded),
        "selected_length_m": round(
            sum(
                float(s["length_m"])
                for s in rehab_schemes.list_schemes(store, programme_code=str(programme["code"]))
            ),
            1,
        ),
        "partial": not candidates or bool(deferred),
    }


def set_programme_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a programme on; completion needs no live schemes."""
    actor = require_actor(actor)
    target = specs.require_choice(status, PROGRAMME_STATUSES, "status")
    with store.transaction():
        programme = get_programme(store, code)
        if target == "approved" and programme["generated_on"] is None:
            raise conflict("an ungenerated programme cannot be approved")
        if target == "complete":
            live = [
                scheme
                for scheme in rehab_schemes.list_schemes(
                    store, programme_code=str(programme["code"])
                )
                if scheme["status"] not in rehab_schemes.TERMINAL_STATUSES
            ]
            if live:
                raise conflict("programme has schemes not yet verified, rejected or cancelled")
        return entities.set_status(
            store,
            actor,
            PROGRAMME_REGISTRY,
            PROGRAMME_TRANSITIONS,
            PROGRAMME_STATUSES,
            get_programme,
            code,
            target,
        )
