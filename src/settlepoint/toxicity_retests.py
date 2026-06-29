"""Repeat/retest workflow after an invalid or exceeding WET test.

A retest is opened against the original test with a stated
reason and owner, optionally scheduled by a due date, and can
only complete against a replacement test from the same
programme sampled no earlier than the original. Cancelling
keeps the row; nothing about the original test is rewritten.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, queries, specs, toxicity_tests
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
RETEST_REASONS = ("invalid_test", "limit_exceedance", "suspect_result", "routine_repeat")
RETEST_STATUSES = ("open", "scheduled", "complete", "cancelled")
RETEST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("scheduled", "complete", "cancelled"),
    "scheduled": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
RETEST_REGISTRY = entities.Registry("toxicity_retests", "toxicity retest", "toxicity_retest")

_SELECT = (
    "SELECT r.*, t.programme_code, t.sampled_on AS test_sampled_on,"
    " p.plant_code FROM toxicity_retests r"
    " JOIN toxicity_tests t ON t.code = r.test_code"
    " JOIN toxicity_programmes p ON p.code = t.programme_code"
)


def get_retest(store: Store, code: str) -> Row:
    return queries.code_row(store, _SELECT + " WHERE r.code = ?", "toxicity retest", code)


def create_retest(
    store: Store,
    actor: str | None,
    code: str,
    test_code: str,
    retest_requested_on: str,
    retest_reason: str,
    retest_owner: str,
    *,
    retest_due_on: str | None = None,
) -> Row:
    """Open a retest against one recorded test."""
    requested = specs.parse_date(retest_requested_on, "requested_on")
    due = specs.parse_date(retest_due_on, "due_on") if retest_due_on else None
    if due is not None and due < requested:
        raise invalid("due_on", "must not precede requested_on")
    values = {
        "requested_on": requested.isoformat(),
        "reason": specs.require_choice(retest_reason, RETEST_REASONS, "reason"),
        "owner": specs.require_text(retest_owner, "owner"),
        "due_on": due.isoformat() if due else None,
        "status": "scheduled" if due else "open",
        "replacement_test_code": None,
        "completed_on": None,
    }

    def _recorded(test: Row) -> None:
        if test["status"] == "voided":
            raise conflict(f"toxicity test {test['code']} is voided")
        if requested.isoformat() < str(test["sampled_on"]):
            raise invalid("requested_on", "must not precede the test sampled_on")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        RETEST_REGISTRY,
        specs.require_code(code),
        toxicity_tests.get_test,
        test_code,
        "test_code",
        values,
        get_retest,
        audit_prefix="test",
        check=_recorded,
    )


def list_retests(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    return queries.plant_status_rows(
        store,
        _SELECT + " WHERE (? IS NULL OR p.plant_code = ?) AND (? IS NULL OR r.status = ?)"
        " ORDER BY r.requested_on, r.code",
        plant_code,
        status,
        RETEST_STATUSES,
    )


def set_retest_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    retest_due_on: str | None = None,
    retest_replacement_test_code: str | None = None,
    retest_completed_on: str | None = None,
) -> Row:
    """Schedule, complete or cancel a retest.

    Scheduling demands a due date; completing demands a
    replacement test from the same programme, sampled no
    earlier than the original, and a completion date no
    earlier than that replacement sample.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, RETEST_STATUSES, "status")
    with store.transaction():
        retest = get_retest(store, code)
        specs.require_transition(
            "toxicity retest", RETEST_TRANSITIONS, str(retest["status"]), target
        )
        if target == "scheduled":
            if not retest_due_on:
                raise invalid("due_on", "scheduling a retest requires a due date")
            due = specs.parse_date(retest_due_on, "due_on")
            if due.isoformat() < str(retest["requested_on"]):
                raise invalid("due_on", "must not precede requested_on")
            store.execute(
                "UPDATE toxicity_retests SET status = ?, due_on = ? WHERE code = ?",
                (target, due.isoformat(), retest["code"]),
            )
        elif target == "complete":
            if not retest_replacement_test_code:
                raise invalid(
                    "replacement_test_code", "completing a retest requires a replacement test"
                )
            replacement = toxicity_tests.get_test(store, retest_replacement_test_code)
            if replacement["code"] == retest["test_code"]:
                raise invalid("replacement_test_code", "must differ from the original test")
            if replacement["programme_code"] != retest["programme_code"]:
                raise invalid(
                    "replacement_test_code", "must belong to the same programme as the original"
                )
            if replacement["status"] == "voided":
                raise conflict(f"toxicity test {replacement['code']} is voided")
            if str(replacement["sampled_on"]) < str(retest["test_sampled_on"]):
                raise invalid(
                    "replacement_test_code", "must be sampled no earlier than the original"
                )
            completed = (
                specs.parse_date(retest_completed_on, "completed_on")
                if retest_completed_on
                else specs.as_of_day(None)
            )
            if completed.isoformat() < str(replacement["sampled_on"]):
                raise invalid("completed_on", "must not precede the replacement sampled_on")
            if completed.isoformat() < str(retest["requested_on"]):
                raise invalid("completed_on", "must not precede requested_on")
            store.execute(
                "UPDATE toxicity_retests SET status = ?, replacement_test_code = ?,"
                " completed_on = ? WHERE code = ?",
                (target, replacement["code"], completed.isoformat(), retest["code"]),
            )
        else:
            store.execute(
                "UPDATE toxicity_retests SET status = ? WHERE code = ?", (target, retest["code"])
            )
        store.audit(actor, "status", "toxicity_retest", str(retest["code"]), target)
    return get_retest(store, str(retest["code"]))
