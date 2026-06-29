"""Whole-effluent toxicity tests and their dilution series.

Programmes (species, kind, endpoint, interval and toxic-unit
limit) live in ``toxicity``; this module records the tests run
under them: the sample and its bench conditions, and the
dilution series (effluent percentages with replicate mean/SD
responses, the 0% row being the control) that
``toxicity_evaluation`` judges. Bench conditions outside the
quality criteria are recorded as measured and invalidate the
evaluation; only impossible values are refused here.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
TEST_STATUSES = ("recorded", "voided")
TEST_REGISTRY = entities.Registry("toxicity_tests", "toxicity test", "toxicity_test")


def _bounded(value: float, field: str, maximum: float) -> float:
    """A measured percentage/scale value inside its physical range."""
    checked = specs.require_non_negative(value, field)
    if checked > maximum:
        raise invalid(field, f"must be at most {maximum:g}")
    return checked


_TEST_SELECT = (
    "SELECT t.*, p.plant_code, p.species, p.test_kind, p.endpoint,"
    " p.tu_limit, p.control_min_survival_pct, p.interval_days"
    " FROM toxicity_tests t"
    " JOIN toxicity_programmes p ON p.code = t.programme_code"
)


def get_test(store: Store, code: str) -> Row:
    test = queries.code_row(store, _TEST_SELECT + " WHERE t.code = ?", "toxicity test", code)
    counts = store.query_one_required(
        "SELECT COUNT(*) AS dilutions FROM toxicity_dilutions WHERE test_code = ?", (test["code"],)
    )
    return {**test, "dilutions": int(counts["dilutions"])}


def list_tests(
    store: Store,
    programme_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    programme = specs.optional_code(programme_code, "programme")
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, TEST_STATUSES, "status")
    return queries.dated_rows(
        store,
        _TEST_SELECT
        + " WHERE (? IS NULL OR t.programme_code = ?) AND (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR t.status = ?)"
        " AND (? IS NULL OR t.sampled_on >= ?) AND (? IS NULL OR t.sampled_on <= ?)"
        " ORDER BY t.sampled_on, t.programme_code, t.code",
        [programme, plant, wanted],
        since,
        until,
    )


def void_test(store: Store, actor: str | None, code: str, test_void_reason: str) -> Row:
    """Void a recorded test with a stated reason; history is kept."""
    actor = require_actor(actor)
    reason = specs.require_text(test_void_reason, "void_reason")
    with store.transaction():
        test = get_test(store, code)
        if test["status"] == "voided":
            raise conflict(f"toxicity test {test['code']} is already voided")
        store.execute(
            "UPDATE toxicity_tests SET status = 'voided', void_reason = ? WHERE code = ?",
            (reason, test["code"]),
        )
        store.audit(actor, "void", "toxicity_test", str(test["code"]), reason)
    return get_test(store, str(test["code"]))
