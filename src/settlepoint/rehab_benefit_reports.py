"""Rehab benefit reporting: summaries, trend, ranking, watchlist.

Verification and benefit recording live in ``rehab_benefits``;
every figure here is derived from the recorded benefit
measurements and scheme stages, with the collapses-avoided
estimate kept as an estimate, never a count.
"""

from __future__ import annotations

from settlepoint import ranking, rehab_schemes, specs
from settlepoint.rehab_benefits import Row, _benefit_rows
from settlepoint.store import Store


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
