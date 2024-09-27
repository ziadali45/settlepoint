"""Reuse quality assessments, incidents and tier recommendations.

An assessment snapshots the tier limits it was judged against, so
later limit edits never rewrite a past verdict. A parameter with
no tier limit is refused, and an unmeasured tier limit makes the
verdict incomplete, never compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, reuse_tiers, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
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


_ASSESSMENT_SELECT = (
    "SELECT a.*, s.plant_code, s.tier_code, s.status AS scheme_status,"
    " s.price_cents_per_m3, r.parameter AS result_parameter,"
    " r.measured_value, r.limit_value, r.comparator, r.ratio_pct, r.passed"
    " FROM reuse_assessments a JOIN reuse_schemes s ON s.code = a.scheme_code"
    " LEFT JOIN reuse_assessment_results r ON r.assessment_code = a.code"
)


def _group_assessments(rows: list[Row]) -> list[Row]:
    grouped: dict[str, tuple[Row, list[Row]]] = {}
    for row in rows:
        entry = grouped.setdefault(str(row["code"]), (row, []))
        if row["result_parameter"] is not None:
            entry[1].append(
                {
                    "parameter": row["result_parameter"],
                    "measured_value": row["measured_value"],
                    "limit_value": row["limit_value"],
                    "comparator": row["comparator"],
                    "ratio_pct": row["ratio_pct"],
                    "passed": row["passed"],
                }
            )
    payloads = []
    for row, results in grouped.values():
        clean = {
            key: row[key]
            for key in row
            if key
            not in (
                "result_parameter",
                "measured_value",
                "limit_value",
                "comparator",
                "ratio_pct",
                "passed",
            )
        }
        payloads.append(assessment_payload(clean, results))
    return payloads


def get_assessment(store: Store, code: str) -> Row:
    rows = store.query_all(
        _ASSESSMENT_SELECT + " WHERE a.code = ? ORDER BY r.parameter", (specs.require_code(code),)
    )
    if not rows:
        raise not_found("reuse assessment", specs.require_code(code))
    return _group_assessments(rows)[0]


def list_assessments(
    store: Store,
    scheme_code: str | None = None,
    verdict: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    scheme = specs.optional_code(scheme_code, "scheme")
    checked = specs.optional_choice(verdict, VERDICTS, "verdict")
    rows = store.query_all(
        _ASSESSMENT_SELECT
        + " WHERE (? IS NULL OR a.scheme_code = ?) AND (? IS NULL OR a.verdict = ?)"
        " AND (? IS NULL OR a.assessed_on >= ?) AND (? IS NULL OR a.assessed_on <= ?)"
        " ORDER BY a.assessed_on DESC, a.code, r.parameter",
        (scheme, scheme, checked, checked, *specs.optional_date_range(since, until)),
    )
    return _group_assessments(rows)
