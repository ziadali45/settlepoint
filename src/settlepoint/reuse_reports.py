"""Reuse reporting: tier recommendations, summary, trend, ranking.

A recommendation re-judges the latest assessment's measured
values against every active tier for the scheme's use. A tier
only counts as met when every one of its limits was measured
and passed; unmeasured limits are uncertainty, not compliance.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, reuse_quality, reuse_tiers, specs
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


def reuse_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Compliance, supply fulfilment and revenue for one plant period."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    schemes = store.query_one_required(
        "SELECT COUNT(*) AS schemes,"
        " COALESCE(SUM(status = 'active'), 0) AS active_schemes,"
        " COALESCE(SUM(status = 'on_hold'), 0) AS on_hold_schemes,"
        " COALESCE(SUM(CASE WHEN status IN ('active', 'on_hold')"
        " THEN contracted_demand_m3d ELSE 0 END), 0) AS contracted_demand_m3d"
        " FROM reuse_schemes WHERE plant_code = ?",
        (plant["code"],),
    )
    assessed = store.query_one_required(
        "SELECT COUNT(*) AS assessments,"
        " COALESCE(SUM(a.verdict = 'compliant'), 0) AS compliant,"
        " COALESCE(SUM(a.verdict = 'noncompliant'), 0) AS noncompliant,"
        " COALESCE(SUM(a.verdict = 'incomplete'), 0) AS incomplete,"
        " COALESCE(SUM(a.supplied_m3), 0) AS supplied_m3,"
        " COALESCE(SUM(a.demand_m3), 0) AS demand_m3,"
        " COALESCE(SUM(a.supplied_m3 * s.price_cents_per_m3), 0) AS revenue_cents"
        " FROM reuse_assessments a JOIN reuse_schemes s ON s.code = a.scheme_code"
        " WHERE s.plant_code = ? AND a.assessed_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    worst_rows = store.query_all(
        "SELECT a.worst_parameter AS parameter, COUNT(*) AS assessments,"
        " MAX(a.worst_ratio_pct) AS max_ratio_pct"
        " FROM reuse_assessments a JOIN reuse_schemes s ON s.code = a.scheme_code"
        " WHERE s.plant_code = ? AND a.assessed_on BETWEEN ? AND ?"
        " AND a.worst_parameter IS NOT NULL"
        " GROUP BY a.worst_parameter ORDER BY assessments DESC, parameter",
        (plant["code"], start, end),
    )
    incidents = store.query_one_required(
        "SELECT COUNT(*) AS incidents,"
        " COALESCE(SUM(i.status <> 'closed'), 0) AS open_incidents"
        " FROM reuse_incidents i JOIN reuse_schemes s ON s.code = i.scheme_code"
        " WHERE s.plant_code = ? AND i.opened_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    total = int(assessed["assessments"])
    supplied, demand = float(assessed["supplied_m3"]), float(assessed["demand_m3"])
    revenue = round(float(assessed["revenue_cents"]))
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "schemes": int(schemes["schemes"]),
        "active_schemes": int(schemes["active_schemes"]),
        "on_hold_schemes": int(schemes["on_hold_schemes"]),
        "contracted_demand_m3d": round(float(schemes["contracted_demand_m3d"]), 3),
        "assessments": total,
        "compliant_assessments": int(assessed["compliant"]),
        "noncompliant_assessments": int(assessed["noncompliant"]),
        "incomplete_assessments": int(assessed["incomplete"]),
        "compliance_pct": ranking.pct(int(assessed["compliant"]), total),
        "supplied_m3": round(supplied, 3),
        "demand_m3": round(demand, 3),
        "fulfilment_pct": ranking.pct(supplied, demand),
        "shortfall_m3": round(max(demand - supplied, 0.0), 3),
        "revenue_cents": revenue,
        "revenue": specs.format_money(revenue),
        "worst_parameters": [
            {
                "parameter": row["parameter"],
                "assessments": int(row["assessments"]),
                "max_ratio_pct": row["max_ratio_pct"],
            }
            for row in worst_rows
        ],
        "incidents": int(incidents["incidents"]),
        "open_incidents": int(incidents["open_incidents"]),
        "partial": total == 0,
    }


def reuse_trend(store: Store, plant_code: str) -> Row:
    """Monthly compliance and supply fulfilment for one plant."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(a.assessed_on, 1, 7) AS month, COUNT(*) AS assessments,"
        " SUM(a.verdict = 'compliant') AS compliant,"
        " SUM(a.supplied_m3) AS supplied_m3, SUM(a.demand_m3) AS demand_m3,"
        " SUM(a.supplied_m3 * s.price_cents_per_m3) AS revenue_cents"
        " FROM reuse_assessments a JOIN reuse_schemes s ON s.code = a.scheme_code"
        " WHERE s.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "assessments": int(row["assessments"]),
            "compliant_assessments": int(row["compliant"]),
            "compliance_pct": ranking.pct(int(row["compliant"]), int(row["assessments"])),
            "supplied_m3": round(float(row["supplied_m3"]), 3),
            "demand_m3": round(float(row["demand_m3"]), 3),
            "fulfilment_pct": ranking.pct(float(row["supplied_m3"]), float(row["demand_m3"])),
            "revenue_cents": round(float(row["revenue_cents"])),
        }
        for row in rows
    ]
    return {
        "plant_code": plant["code"],
        "months": months,
        **ranking.best_worst_months(months, "compliance_pct"),
    }


def compare_reuse(store: Store, since: str, until: str) -> Row:
    """Rank plants by reuse compliance over a shared period."""
    return ranking.compare_plants(
        store, since, until, reuse_summary, "compliance_pct", "best_compliance"
    )
