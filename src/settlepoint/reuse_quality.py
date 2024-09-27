"""Reuse quality assessments, incidents and tier recommendations.

An assessment snapshots the tier limits it was judged against, so
later limit edits never rewrite a past verdict. A parameter with
no tier limit is refused, and an unmeasured tier limit makes the
verdict incomplete, never compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, reuse_tiers, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
VERDICTS = ("compliant", "noncompliant", "incomplete")


def judge_result(measured_value: float, limit_value: float, comparator: str) -> Row:
    """Pass/fail and limit-consumption ratio for one measured result."""
    if comparator == "max":
        passed = measured_value <= limit_value
        ratio = ranking.pct(measured_value, limit_value, 2)
    else:
        passed = measured_value >= limit_value
        ratio = ranking.pct(limit_value, measured_value, 2) if measured_value else None
    return {"passed": passed, "ratio_pct": ratio}


def assessment_payload(row: Row, results: list[Row]) -> Row:
    supplied, demand = float(row["supplied_m3"]), float(row["demand_m3"])
    problems: list[str] = []
    if row["verdict"] == "noncompliant":
        problems.append("quality_noncompliant")
    if row["verdict"] == "incomplete":
        problems.append("quality_incomplete")
    if supplied < demand:
        problems.append("supply_shortfall")
    if supplied > 0 and row["scheme_status"] == "on_hold":
        problems.append("supply_while_on_hold")
    revenue = round(supplied * int(row["price_cents_per_m3"]))
    return {
        **{key: row[key] for key in row if key not in ("scheme_status", "price_cents_per_m3")},
        "results": [
            {
                **item,
                "passed": bool(item["passed"]),
                "unit": specs.PARAMETER_UNITS[str(item["parameter"])][0],
            }
            for item in results
        ],
        "failed_parameters": [item["parameter"] for item in results if not item["passed"]],
        "fulfilment_pct": ranking.pct(supplied, demand),
        "shortfall_m3": round(max(demand - supplied, 0.0), 3),
        "revenue_cents": revenue,
        "revenue": specs.format_money(revenue),
        "problems": problems,
        "compliant": row["verdict"] == "compliant",
    }


def measured_results(assessment_results: dict[str, float]) -> dict[str, float]:
    """Validate measured parameter values, refusing duplicates by case."""
    if not assessment_results:
        raise invalid("results", "at least one measured parameter is required")
    measured: dict[str, float] = {}
    for parameter_name, measured_value in assessment_results.items():
        parameter = specs.require_choice(parameter_name, specs.PARAMETERS, "parameter")
        if parameter in measured:
            raise invalid("parameter", f"duplicate result for {parameter}")
        value = specs.require_non_negative(measured_value, parameter)
        if parameter == "ph" and value > 14.0:
            raise invalid(parameter, "pH must be between 0 and 14")
        measured[parameter] = value
    return measured


def record_assessment(
    store: Store,
    actor: str | None,
    code: str,
    scheme_code: str,
    assessed_on: str,
    assessment_supplied_m3: float,
    assessment_results: dict[str, float],
    *,
    assessment_demand_m3: float | None = None,
) -> Row:
    """Record a dated quality assessment and supply for one scheme."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on").isoformat()
    supplied = specs.require_non_negative(assessment_supplied_m3, "supplied_m3")
    demand = (
        None
        if assessment_demand_m3 is None
        else specs.require_non_negative(assessment_demand_m3, "demand_m3")
    )
    measured = measured_results(assessment_results)
    with store.transaction():
        scheme = store.fetch_code("reuse_schemes", "reuse scheme", scheme_code)
        if scheme["status"] in ("suspended", "closed"):
            raise conflict(f"a {scheme['status']} scheme cannot be assessed")
        if store.exists("reuse_assessments", code):
            raise duplicate("reuse assessment", code)
        limits = {
            str(limit["parameter"]): limit
            for limit in reuse_tiers.tier_limits(store, str(scheme["tier_code"]))
        }
        if not limits:
            raise conflict("the scheme tier has no parameter limits to assess against")
        unlimited = sorted(set(measured) - set(limits))
        if unlimited:
            raise invalid("parameter", f"no tier limit for {', '.join(unlimited)}")
        judged = []
        for parameter in sorted(measured):
            limit = limits[parameter]
            judged.append(
                {
                    "parameter": parameter,
                    "measured_value": measured[parameter],
                    "limit_value": float(limit["limit_value"]),
                    "comparator": limit["comparator"],
                    **judge_result(
                        measured[parameter], float(limit["limit_value"]), str(limit["comparator"])
                    ),
                }
            )
        failures = [item for item in judged if not item["passed"]]
        unmeasured = sorted(set(limits) - set(measured))
        verdict_name = "noncompliant" if failures else "incomplete" if unmeasured else "compliant"
        worst = max(
            judged,
            key=lambda item: (
                item["ratio_pct"] is None,
                float(item["ratio_pct"]) if item["ratio_pct"] is not None else 0.0,
            ),
        )
        demand_m3 = float(scheme["contracted_demand_m3d"]) if demand is None else demand
        row: Row = {
            "code": code,
            "scheme_code": scheme["code"],
            "assessed_on": day,
            "supplied_m3": supplied,
            "demand_m3": demand_m3,
            "verdict": verdict_name,
            "worst_parameter": worst["parameter"],
            "worst_ratio_pct": worst["ratio_pct"],
            "plant_code": scheme["plant_code"],
            "tier_code": scheme["tier_code"],
            "scheme_status": scheme["status"],
            "price_cents_per_m3": scheme["price_cents_per_m3"],
            "unmeasured_parameters": unmeasured,
        }
        store.insert_row(
            "reuse_assessments",
            {
                "code": code,
                "scheme_code": scheme["code"],
                "assessed_on": day,
                "supplied_m3": supplied,
                "demand_m3": demand_m3,
                "verdict": verdict_name,
                "worst_parameter": worst["parameter"],
                "worst_ratio_pct": worst["ratio_pct"],
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        for item in judged:
            store.insert_reading(
                "reuse_assessment_results",
                {
                    "assessment_code": code,
                    "parameter": item["parameter"],
                    "measured_value": item["measured_value"],
                    "limit_value": item["limit_value"],
                    "comparator": item["comparator"],
                    "ratio_pct": item["ratio_pct"],
                    "passed": int(bool(item["passed"])),
                },
            )
        store.audit(actor, "assess", "reuse_scheme", str(scheme["code"]), code)
    return assessment_payload(row, judged)
