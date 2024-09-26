"""Reuse quality assessments, incidents and tier recommendations.

An assessment snapshots the tier limits it was judged against, so
later limit edits never rewrite a past verdict. A parameter with
no tier limit is refused, and an unmeasured tier limit makes the
verdict incomplete, never compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, specs
from settlepoint.errors import invalid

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
