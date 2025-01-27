"""Measurement uncertainty budgets and QC control charts.

A budget combines standard uncertainties root-sum-square:
``u_c = sqrt(sum((c_i * u_i)^2))`` and expanded uncertainty
``U = k * u_c`` with ``k = 2`` by default (about 95% coverage for
a normal measurand). A component stated as a half-width is divided
by its distribution divisor: rectangular ``sqrt(3)``, triangular
``sqrt(6)``, normal ``1`` (already a standard uncertainty).

Control-chart rules are a documented Westgard-style subset judged
on z-scores against the method QC target and standard deviation:
``1_3s`` reject, ``2_2s`` reject, ``R_4s`` reject, ``4_1s``
reject, ``10x`` reject, and ``1_2s`` as a warning only.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import entities, ranking, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
DISTRIBUTIONS = ("normal", "rectangular", "triangular")
DIVISORS = {"normal": 1.0, "rectangular": math.sqrt(3.0), "triangular": math.sqrt(6.0)}
BUDGET_REGISTRY = entities.Registry(
    "lab_uncertainty_budgets", "uncertainty budget", "lab_uncertainty_budget"
)


def standard_uncertainty(distribution: str, input_value: float) -> float:
    """Standard uncertainty of one component from its stated input."""
    checked = specs.require_choice(distribution, DISTRIBUTIONS, "distribution")
    value = specs.require_non_negative(input_value, "input_value")
    return value / DIVISORS[checked]


def combine(components: list[Row], coverage_factor: float) -> Row:
    """Root-sum-square combination and expanded uncertainty."""
    variance = sum(
        (float(component["sensitivity"]) * float(component["standard_uncertainty"])) ** 2
        for component in components
    )
    combined = math.sqrt(variance)
    return {
        "combined_uncertainty": round(combined, 6),
        "expanded_uncertainty": round(coverage_factor * combined, 6),
    }


def create_budget(
    store: Store,
    actor: str | None,
    code: str,
    method_code: str,
    assessed_on: str,
    measurand_value: float,
    *,
    budget_coverage_factor: float = 2.0,
) -> Row:
    """Open an uncertainty budget for a method at a stated level."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on").isoformat()
    value = specs.require_finite(measurand_value, "measurand_value")
    factor = specs.require_positive_at_most(budget_coverage_factor, "coverage_factor", 10.0)

    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", method_code)
        if method["status"] == "retired":
            raise conflict("a retired method cannot take new budgets")
        if store.exists("lab_uncertainty_budgets", code):
            raise duplicate("uncertainty budget", code)
        store.insert_row(
            "lab_uncertainty_budgets",
            {
                "code": code,
                "method_code": method["code"],
                "assessed_on": day,
                "measurand_value": value,
                "coverage_factor": factor,
                "combined_uncertainty": 0.0,
                "expanded_uncertainty": 0.0,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "lab_uncertainty_budget", code, str(method["code"]))
    return get_budget(store, code)


def budget_components(store: Store, budget_code: str) -> list[Row]:
    rows = store.query_all(
        "SELECT * FROM lab_uncertainty_components WHERE budget_code = ? ORDER BY name",
        (budget_code,),
    )
    variance = sum(
        (float(row["sensitivity"]) * float(row["standard_uncertainty"])) ** 2 for row in rows
    )
    return [
        {
            **row,
            "variance_contribution_pct": ranking.pct(
                (float(row["sensitivity"]) * float(row["standard_uncertainty"])) ** 2,
                variance,
            ),
        }
        for row in rows
    ]


def get_budget(store: Store, code: str) -> Row:
    budget = store.fetch_code("lab_uncertainty_budgets", "uncertainty budget", code)
    method = store.fetch_code("lab_methods", "lab method", str(budget["method_code"]))
    components = budget_components(store, str(budget["code"]))
    measurand = float(budget["measurand_value"])
    expanded = float(budget["expanded_uncertainty"])
    return {
        **budget,
        "plant_code": method["plant_code"],
        "parameter": method["parameter"],
        "unit": method["unit"],
        "relative_expanded_pct": round(100.0 * expanded / abs(measurand), 4)
        if measurand
        else None,
        "components": components,
        "partial": not components,
    }


def add_component(
    store: Store,
    actor: str | None,
    budget_code: str,
    component_name: str,
    component_distribution: str,
    component_input_value: float,
    *,
    component_sensitivity: float = 1.0,
) -> Row:
    """Add or replace one component and recompute the budget totals.

    The component write and the combined/expanded update share one
    transaction, so a budget never reports totals that exclude a
    component it lists.
    """
    actor = require_actor(actor)
    name = specs.require_text(component_name, "name", max_length=100)
    distribution = specs.require_choice(component_distribution, DISTRIBUTIONS, "distribution")
    input_value = specs.require_non_negative(component_input_value, "input_value")
    sensitivity = specs.require_positive(component_sensitivity, "sensitivity")
    standard = standard_uncertainty(distribution, input_value)
    with store.transaction():
        budget = store.fetch_code("lab_uncertainty_budgets", "uncertainty budget", budget_code)
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO lab_uncertainty_components (budget_code, name, distribution,"
            " input_value, sensitivity, standard_uncertainty, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (budget_code, name) DO UPDATE SET"
            " distribution = excluded.distribution, input_value = excluded.input_value,"
            " sensitivity = excluded.sensitivity,"
            " standard_uncertainty = excluded.standard_uncertainty,"
            " updated_at = excluded.updated_at",
            (budget["code"], name, distribution, input_value, sensitivity, standard, now, now),
        )
        components = store.query_all(
            "SELECT sensitivity, standard_uncertainty FROM lab_uncertainty_components"
            " WHERE budget_code = ?",
            (budget["code"],),
        )
        totals = combine(components, float(budget["coverage_factor"]))
        store.execute(
            "UPDATE lab_uncertainty_budgets SET combined_uncertainty = ?,"
            " expanded_uncertainty = ? WHERE code = ?",
            (totals["combined_uncertainty"], totals["expanded_uncertainty"], budget["code"]),
        )
        store.audit(actor, "component", "lab_uncertainty_budget", str(budget["code"]), name)
    return get_budget(store, str(budget["code"]))


def evaluate_qc(z_scores: list[float]) -> tuple[str, list[str]]:
    """Verdict for the latest point given the z-score history ending there.

    Reject rules: one point beyond 3s (``1_3s``), two consecutive
    beyond 2s on the same side (``2_2s``), consecutive points more
    than 4s apart (``R_4s``), four consecutive beyond 1s on the
    same side (``4_1s``), ten consecutive on one side of the mean
    (``10x``). One point beyond 2s alone is a ``1_2s`` warning.
    """
    if not z_scores:
        return "accept", []
    latest = z_scores[-1]
    rules: list[str] = []
    if abs(latest) > 3.0:
        rules.append("1_3s")
    if len(z_scores) >= 2:
        previous = z_scores[-2]
        if abs(latest) > 2.0 and abs(previous) > 2.0 and (latest > 0) == (previous > 0):
            rules.append("2_2s")
        if abs(latest - previous) > 4.0:
            rules.append("R_4s")
    if len(z_scores) >= 4:
        last_four = z_scores[-4:]
        if all(z > 1.0 for z in last_four) or all(z < -1.0 for z in last_four):
            rules.append("4_1s")
    if len(z_scores) >= 10:
        last_ten = z_scores[-10:]
        if all(z > 0 for z in last_ten) or all(z < 0 for z in last_ten):
            rules.append("10x")
    if rules:
        return "reject", rules
    if abs(latest) > 2.0:
        return "warning", ["1_2s"]
    return "accept", []


def record_qc(
    store: Store,
    actor: str | None,
    code: str,
    method_code: str,
    measured_on: str,
    measured_value: float,
    *,
    qc_analyst: str = "",
) -> Row:
    """Record one QC result; z-score and chart verdict are computed.

    History is every earlier result for the method in date/code
    order, so back-dating a point judges it against its own past,
    not against results recorded after it.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(measured_on, "measured_on").isoformat()
    value = specs.require_finite(measured_value, "measured_value")
    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", method_code)
        if method["status"] == "retired":
            raise conflict("a retired method cannot take QC results")
        if store.exists("lab_qc_results", code):
            raise duplicate("QC result", code)
        z_score = (value - float(method["qc_target"])) / float(method["qc_sd"])
        history = store.query_all(
            "SELECT z_score FROM lab_qc_results WHERE method_code = ?"
            " AND (measured_on < ? OR (measured_on = ? AND code < ?))"
            " ORDER BY measured_on, code",
            (method["code"], day, day, code),
        )
        verdict, rules = evaluate_qc([float(row["z_score"]) for row in history] + [z_score])
        store.insert_row(
            "lab_qc_results",
            {
                "code": code,
                "method_code": method["code"],
                "measured_on": day,
                "measured_value": value,
                "z_score": round(z_score, 6),
                "verdict": verdict,
                "rules": ",".join(rules),
                "analyst": qc_analyst.strip(),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "qc", "lab_method", str(method["code"]), f"{code} {verdict}")
    row = store.fetch_code("lab_qc_results", "QC result", code)
    return {**row, "rules": row["rules"].split(",") if row["rules"] else []}


def qc_chart(store: Store, method_code: str) -> Row:
    """The control chart series for one method, oldest first."""
    method = store.fetch_code("lab_methods", "lab method", method_code)
    rows = store.query_all(
        "SELECT * FROM lab_qc_results WHERE method_code = ? ORDER BY measured_on, code",
        (method["code"],),
    )
    points = [
        {**row, "rules": row["rules"].split(",") if row["rules"] else []} for row in rows
    ]
    return {
        "method_code": method["code"],
        "plant_code": method["plant_code"],
        "parameter": method["parameter"],
        "qc_target": method["qc_target"],
        "qc_sd": method["qc_sd"],
        "warning_limits": [
            round(float(method["qc_target"]) - 2 * float(method["qc_sd"]), 6),
            round(float(method["qc_target"]) + 2 * float(method["qc_sd"]), 6),
        ],
        "control_limits": [
            round(float(method["qc_target"]) - 3 * float(method["qc_sd"]), 6),
            round(float(method["qc_target"]) + 3 * float(method["qc_sd"]), 6),
        ],
        "points": points,
        "rejects": sum(1 for point in points if point["verdict"] == "reject"),
        "warnings": sum(1 for point in points if point["verdict"] == "warning"),
        "partial": not points,
    }
