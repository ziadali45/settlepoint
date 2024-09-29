"""Reuse reporting: tier recommendations, summary, trend, ranking.

A recommendation re-judges the latest assessment's measured
values against every active tier for the scheme's use. A tier
only counts as met when every one of its limits was measured
and passed; unmeasured limits are uncertainty, not compliance.
"""

from __future__ import annotations

from typing import Any

from settlepoint import reuse_quality, reuse_tiers
from settlepoint.store import Store

Row = dict[str, Any]


def recommend_tier(store: Store, scheme_code: str) -> Row:
    """Upgrade/downgrade/stay advice from the latest assessment."""
    scheme = reuse_tiers.get_scheme(store, scheme_code)
    assessments = reuse_quality.list_assessments(store, str(scheme["code"]))
    tiers = reuse_tiers.list_tiers(
        store, str(scheme["plant_code"]), str(scheme["use_kind"]), "active"
    )
    current = next((tier for tier in tiers if tier["code"] == scheme["tier_code"]), None)
    base: Row = {
        "scheme_code": scheme["code"],
        "plant_code": scheme["plant_code"],
        "use_kind": scheme["use_kind"],
        "current_tier_code": scheme["tier_code"],
        "current_quality_rank": scheme["tier_quality_rank"],
        "scheme_status": scheme["status"],
    }
    if not assessments:
        return {
            **base,
            "action": "assess_first",
            "recommended_tier_code": None,
            "latest_assessed_on": None,
            "latest_verdict": None,
            "tier_evaluations": [],
            "partial": True,
        }
    latest = assessments[0]
    measured = {item["parameter"]: float(item["measured_value"]) for item in latest["results"]}
    evaluations = []
    for tier in tiers:
        failures, unmeasured = [], []
        for limit in tier["limits"]:
            parameter = str(limit["parameter"])
            if parameter not in measured:
                unmeasured.append(parameter)
            elif not reuse_quality.judge_result(
                measured[parameter], float(limit["limit_value"]), str(limit["comparator"])
            )["passed"]:
                failures.append(parameter)
        evaluations.append(
            {
                "tier_code": tier["code"],
                "quality_rank": tier["quality_rank"],
                "limits": len(tier["limits"]),
                "failed_parameters": failures,
                "unmeasured_parameters": unmeasured,
                "met": bool(tier["limits"]) and not failures and not unmeasured,
            }
        )
    met = [item for item in evaluations if item["met"]]
    best = min(met, key=lambda item: int(item["quality_rank"]), default=None)
    current_rank = int(scheme["tier_quality_rank"])
    if best is None:
        action, recommended = "hold_and_investigate", None
    elif int(best["quality_rank"]) < current_rank:
        action, recommended = "upgrade", best["tier_code"]
    elif int(best["quality_rank"]) > current_rank:
        action, recommended = "downgrade", best["tier_code"]
    else:
        action, recommended = "stay", best["tier_code"]
    return {
        **base,
        "action": action,
        "recommended_tier_code": recommended,
        "current_tier_active": current is not None,
        "latest_assessed_on": latest["assessed_on"],
        "latest_verdict": latest["verdict"],
        "worst_parameter": latest["worst_parameter"],
        "worst_ratio_pct": latest["worst_ratio_pct"],
        "tier_evaluations": evaluations,
        "partial": action == "hold_and_investigate" or current is None,
    }
