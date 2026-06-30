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

from settlepoint import entities, queries, specs, toxicity
from settlepoint.errors import conflict, duplicate, invalid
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


def create_test(
    store: Store,
    actor: str | None,
    code: str,
    programme_code: str,
    test_sampled_on: str,
    test_started_on: str,
    test_laboratory: str,
    test_control_survival_pct: float,
    *,
    test_temperature_c: float = 23.0,
    test_dissolved_oxygen_mg_l: float = 7.0,
    test_ph: float = 7.5,
) -> Row:
    """Record one WET test under an active programme.

    Bench conditions outside the quality criteria are recorded
    as measured and invalidate the evaluation; only impossible
    values (pH above 14, survival above 100%) are refused here.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    sampled = specs.parse_date(test_sampled_on, "sampled_on")
    started = specs.parse_date(test_started_on, "started_on")
    if started < sampled:
        raise invalid("started_on", "must not precede sampled_on")
    values: dict[str, Any] = {
        "sampled_on": sampled.isoformat(),
        "started_on": started.isoformat(),
        "laboratory": specs.require_text(test_laboratory, "laboratory"),
        "control_survival_pct": _bounded(test_control_survival_pct, "control_survival_pct", 100.0),
        "temperature_c": _bounded(test_temperature_c, "temperature_c", 40.0),
        "dissolved_oxygen_mg_l": specs.require_non_negative(
            test_dissolved_oxygen_mg_l, "dissolved_oxygen_mg_l"
        ),
        "ph": _bounded(test_ph, "ph", 14.0),
        "status": "recorded",
        "void_reason": "",
    }

    def _active(programme: Row) -> None:
        if programme["status"] != "active":
            raise conflict(f"toxicity programme {programme['code']} is {programme['status']}")

    return entities.create_child_entity(
        store,
        actor,
        TEST_REGISTRY,
        code,
        toxicity.get_programme,
        programme_code,
        "programme_code",
        values,
        get_test,
        audit_prefix="programme",
        check=_active,
    )


def list_dilutions(store: Store, test_code: str) -> list[Row]:
    test = get_test(store, test_code)
    return store.query_all(
        "SELECT * FROM toxicity_dilutions WHERE test_code = ? ORDER BY effluent_pct",
        (test["code"],),
    )


def add_dilution(
    store: Store,
    actor: str | None,
    test_code: str,
    dilution_effluent_pct: float,
    dilution_replicates: int,
    dilution_mean_response: float,
    dilution_sd_response: float,
) -> Row:
    """Add one dilution row; 0% effluent is the control row.

    Responses are in endpoint units (survival percent,
    offspring per female, mg growth); a survival mean above
    100% is impossible and refused, other endpoints are only
    bounded below by zero.
    """
    actor = require_actor(actor)
    effluent = _bounded(dilution_effluent_pct, "effluent_pct", 100.0)
    replicates = specs.require_whole(dilution_replicates, "replicates", 1, 100)
    mean = specs.require_non_negative(dilution_mean_response, "mean_response")
    sd = specs.require_non_negative(dilution_sd_response, "sd_response")
    with store.transaction():
        test = get_test(store, test_code)
        if test["status"] == "voided":
            raise conflict(f"toxicity test {test['code']} is voided")
        if test["endpoint"] == "survival" and mean > 100.0:
            raise invalid("mean_response", "survival response must be at most 100")
        clash = store.query_one(
            "SELECT effluent_pct FROM toxicity_dilutions WHERE test_code = ? AND effluent_pct = ?",
            (test["code"], effluent),
        )
        if clash is not None:
            raise duplicate("toxicity dilution", f"{test['code']}/{effluent:g}")
        store.insert_reading(
            "toxicity_dilutions",
            {
                "test_code": test["code"],
                "effluent_pct": effluent,
                "replicates": replicates,
                "mean_response": mean,
                "sd_response": sd,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(
            actor, "dilution", "toxicity_test", str(test["code"]), f"effluent_pct={effluent:g}"
        )
    return {
        "test_code": test["code"],
        "programme_code": test["programme_code"],
        "plant_code": test["plant_code"],
        "effluent_pct": effluent,
        "replicates": replicates,
        "mean_response": mean,
        "sd_response": sd,
        "is_control": effluent == 0.0,
    }
