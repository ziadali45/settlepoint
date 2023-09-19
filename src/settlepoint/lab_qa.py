"""Laboratory quality assurance: duplicates, spikes, blanks, standards.

Compliance results are only as trustworthy as the bench work behind
them. QA checks record what a method should have found against
what it measured: duplicate pairs by relative percent difference,
spikes and standards by recovery, blanks by contamination against
a reporting limit. Acceptance bands are stated constants, and the
summary reports pass rates per kind and parameter so a drifting
method is visible before it reaches a consent return.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

# Acceptance bands: duplicates within 20% RPD, spike/standard
# recovery 80-120%, blanks at or below 10% of the reporting limit
# supplied as the expected value.
DUPLICATE_MAX_RPD_PCT = 20.0
RECOVERY_MIN_PCT = 80.0
RECOVERY_MAX_PCT = 120.0
BLANK_MAX_FRACTION = 0.1


def evaluate(kind: str, expected: float, measured: float) -> dict[str, Any]:
    """Pass/fail and the metric behind it for one QA check."""
    if kind == "duplicate":
        mean = (expected + measured) / 2.0
        rpd = abs(expected - measured) / mean * 100.0 if mean else 0.0
        return {
            "metric": "rpd_pct",
            "metric_value": round(rpd, 2),
            "passed": rpd <= DUPLICATE_MAX_RPD_PCT,
        }
    if kind in ("spike", "standard"):
        if expected <= 0:
            raise invalid("expected_value", "recovery checks need a positive expected value")
        recovery = measured / expected * 100.0
        return {
            "metric": "recovery_pct",
            "metric_value": round(recovery, 2),
            "passed": RECOVERY_MIN_PCT <= recovery <= RECOVERY_MAX_PCT,
        }
    if kind == "blank":
        limit = expected * BLANK_MAX_FRACTION
        return {
            "metric": "blank_fraction_of_limit",
            "metric_value": round(measured / expected, 4) if expected else None,
            "passed": measured <= limit,
        }
    raise invalid("kind", f"must be one of {', '.join(specs.QA_KINDS)}")


def record_check(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    parameter: str,
    kind: str,
    checked_on: str,
    expected_value: float,
    measured_value: float,
    *,
    analyst: str = "",
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.QA_KINDS, "kind")
    parameter, unit = specs.check_parameter_unit(
        parameter, specs.PARAMETER_UNITS.get(parameter.strip().lower(), ("",))[0]
    )
    day = specs.parse_date(checked_on, "checked_on").isoformat()
    expected = specs.require_non_negative(expected_value, "expected_value")
    measured = specs.require_non_negative(measured_value, "measured_value")
    verdict = evaluate(kind, expected, measured)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("qa_checks", code):
            raise duplicate("QA check", code)
        store.execute(
            "INSERT INTO qa_checks (code, plant_code, parameter, kind, checked_on,"
            " expected_value, measured_value, unit, analyst, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                parameter,
                kind,
                day,
                expected,
                measured,
                unit,
                analyst.strip(),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "record",
            "qa_check",
            code,
            f"{kind} {parameter} {'pass' if verdict['passed'] else 'FAIL'}",
        )
    return {**get_check(store, code), **verdict}


def get_check(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("qa_checks", "QA check", code)
    return {
        **row,
        **evaluate(str(row["kind"]), float(row["expected_value"]), float(row["measured_value"])),
    }


def list_checks(
    store: Store,
    plant_code: str | None = None,
    kind: str | None = None,
    parameter: str | None = None,
    *,
    failures_only: bool = False,
) -> list[dict[str, Any]]:
    filters: dict[str, Any] = {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "kind": specs.optional_choice(kind, specs.QA_KINDS, "kind"),
        "parameter": specs.optional_choice(parameter, specs.PARAMETERS, "parameter"),
    }
    rows = store.list_rows("qa_checks", "checked_on DESC, code", filters)
    evaluated = [
        {
            **row,
            **evaluate(
                str(row["kind"]), float(row["expected_value"]), float(row["measured_value"])
            ),
        }
        for row in rows
    ]
    return [row for row in evaluated if not row["passed"]] if failures_only else evaluated


def qa_summary(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Pass rates by kind and parameter, with the failures named."""
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT * FROM qa_checks WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR checked_on >= ?) AND (? IS NULL OR checked_on <= ?)"
        " ORDER BY checked_on, code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
    evaluated = [
        {
            **row,
            **evaluate(
                str(row["kind"]), float(row["expected_value"]), float(row["measured_value"])
            ),
        }
        for row in rows
    ]

    def grouped(key: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = {}
        for row in evaluated:
            buckets.setdefault(str(row[key]), []).append(row)
        return [
            {
                key: name,
                "checks": len(items),
                "passed": sum(1 for item in items if item["passed"]),
                "pass_rate_pct": round(
                    100.0 * sum(1 for item in items if item["passed"]) / len(items), 1
                ),
            }
            for name, items in sorted(buckets.items())
        ]

    failures = [row for row in evaluated if not row["passed"]]
    return {
        "plant_code": plant,
        "since": since,
        "until": until,
        "checks": len(evaluated),
        "passed": len(evaluated) - len(failures),
        "failed": len(failures),
        "pass_rate_pct": round(100.0 * (len(evaluated) - len(failures)) / len(evaluated), 1)
        if evaluated
        else None,
        "by_kind": grouped("kind"),
        "by_parameter": grouped("parameter"),
        "failures": failures,
        "partial": not evaluated,
    }
