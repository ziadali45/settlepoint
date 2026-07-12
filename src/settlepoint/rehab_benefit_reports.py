"""Rehab benefit reporting: summaries, trend, ranking, watchlist.

Verification and benefit recording live in ``rehab_benefits``;
every figure here is derived from the recorded benefit
measurements and scheme stages, with the collapses-avoided
estimate kept as an estimate, never a count.
"""

from __future__ import annotations

from settlepoint import ranking, rehab_schemes, specs
from settlepoint.rehab_benefits import Row, _dress_benefit
from settlepoint.store import Store


def _benefit_rows(
    store: Store, catchment_code: str | None, programme_code: str | None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    programme = specs.optional_code(programme_code, "programme")
    rows = store.query_all(
        "SELECT b.*, s.pipe_code, s.method, p.catchment_code, ct.plant_code"
        " FROM rehab_benefits b JOIN rehab_schemes s ON s.code = b.scheme_code"
        " JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments ct ON ct.code = p.catchment_code"
        " WHERE (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR s.programme_code = ?)"
        " ORDER BY b.measured_on, b.code",
        (catchment, catchment, programme, programme),
    )
    return [_dress_benefit(row) for row in rows]


def benefit_summary(
    store: Store, catchment_code: str | None = None, programme_code: str | None = None
) -> Row:
    """Latest benefit per scheme, totalled without double counting.

    A scheme measured twice contributes its newest record only;
    summing every measurement would count the same infiltration
    reduction once per visit.
    """
    rows = _benefit_rows(store, catchment_code, programme_code)
    latest: dict[str, Row] = {}
    for row in rows:
        latest[str(row["scheme_code"])] = row
    current = list(latest.values())
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "programme_code": specs.optional_code(programme_code, "programme"),
        "measurements": len(rows),
        "schemes": len(current),
        "infiltration_reduction_l_s": round(
            sum(float(r["infiltration_reduction_l_s"]) for r in current), 3
        ),
        "infiltration_reduction_m3_year": round(
            sum(float(r["infiltration_reduction_m3_year"]) for r in current), 1
        ),
        "collapses_avoided": round(sum(float(r["collapses_avoided"]) for r in current), 4),
        "collapses_basis": "stated grade hazards per km-year; see each record basis",
        "schemes_without_reduction": [
            r["scheme_code"] for r in current if float(r["infiltration_reduction_l_s"]) <= 0
        ],
        "records": current,
        "partial": not current,
    }


def rehab_summary(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Candidates, schemes and benefit for one catchment window."""
    start, end = specs.require_date_range(since, until)
    benefits = benefit_summary(store, catchment_code=catchment_code)
    measured = [row for row in benefits["records"] if start <= str(row["measured_on"]) <= end]
    stages = rehab_schemes.scheme_summary(store, catchment_code)
    return {
        "catchment_code": catchment_code,
        "since": start,
        "until": end,
        "schemes": stages["schemes"],
        "by_status": stages["by_status"],
        "live_estimated_cost_cents": stages["live_estimated_cost_cents"],
        "delivered_actual_cost_cents": stages["delivered_actual_cost_cents"],
        "benefit_schemes_in_window": len(measured),
        "infiltration_reduction_m3_year": round(
            sum(float(r["infiltration_reduction_m3_year"]) for r in measured), 1
        ),
        "collapses_avoided": round(sum(float(r["collapses_avoided"]) for r in measured), 4),
        "without_selected_option": stages["without_selected_option"],
        "partial": stages["partial"] or not measured,
    }


def rehab_trend(store: Store, catchment_code: str) -> Row:
    """Monthly verified schemes and benefit measurements."""
    rows = _benefit_rows(store, catchment_code, None)
    months = [
        {
            "month": month,
            "measurements": len(group),
            "infiltration_reduction_m3_year": ranking.total(
                group, "infiltration_reduction_m3_year", 1
            ),
        }
        for month, group in ranking.monthly_groups(rows, "measured_on")
    ]
    return {"catchment_code": catchment_code, "months": months, "partial": not months}


def rehab_compare(store: Store, since: str, until: str) -> Row:
    """Rank catchments by measured infiltration reduction."""
    start, end = specs.require_date_range(since, until)
    rows = [r for r in _benefit_rows(store, None, None) if start <= str(r["measured_on"]) <= end]
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["catchment_code"]), []).append(row)
    ranked = sorted(
        (
            {
                "catchment_code": code,
                "plant_code": group[0]["plant_code"],
                "measurements": len(group),
                "infiltration_reduction_m3_year": ranking.total(
                    group, "infiltration_reduction_m3_year", 1
                ),
                "collapses_avoided": ranking.total(group, "collapses_avoided", 4),
            }
            for code, group in grouped.items()
        ),
        key=lambda r: (-float(r["infiltration_reduction_m3_year"]), str(r["catchment_code"])),
    )
    return {
        "since": start,
        "until": end,
        "catchments": ranked,
        "best_catchment": ranked[0]["catchment_code"] if ranked else None,
        "partial": not ranked,
    }


def rehab_watchlist(
    store: Store, catchment_code: str | None = None, as_of: str | None = None
) -> Row:
    """Schemes stuck between stages or delivered unverified."""
    reference = specs.as_of_day(as_of)
    schemes = rehab_schemes.list_schemes(store, catchment_code=catchment_code)
    entries = []
    for scheme in schemes:
        reasons = []
        if scheme["status"] == "delivered":
            reasons.append("delivered_unverified")
        if scheme["status"] in ("proposed", "approved") and scheme["selected_method"] is None:
            reasons.append("no_selected_option")
        if (
            scheme["status"] == "scheduled"
            and scheme["planned_end_on"]
            and str(scheme["planned_end_on"]) < reference.isoformat()
        ):
            reasons.append("past_planned_end")
        if reasons:
            entries.append(
                {
                    "scheme_code": scheme["code"],
                    "pipe_code": scheme["pipe_code"],
                    "catchment_code": scheme["catchment_code"],
                    "status": scheme["status"],
                    "priority_score": scheme["priority_score"],
                    "reasons": reasons,
                }
            )
    entries.sort(key=lambda e: (-float(e["priority_score"]), str(e["scheme_code"])))
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "as_of": reference.isoformat(),
        "schemes": entries,
        "partial": not schemes,
    }
