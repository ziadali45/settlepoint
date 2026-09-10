"""Handlers for whole-effluent toxicity testing commands."""

from __future__ import annotations

from settlepoint import (
    toxicity,
    toxicity_evaluation,
    toxicity_programme_reports,
    toxicity_reports,
    toxicity_retests,
    toxicity_tests,
)
from settlepoint.cli_support import Handler, call, call_negative, ok

TOXICITY_HANDLERS: dict[str, Handler] = {
    "toxicity_programme_add": call(
        toxicity.create_programme,
        "actor",
        "code",
        "plant",
        programme_name="name",
        programme_species="species",
        programme_test_kind="test_kind",
        programme_endpoint="endpoint",
        programme_interval_days="interval_days",
        programme_tu_limit="tu_limit",
        programme_control_min_survival_pct="control_min_survival_pct",
    ),
    "toxicity_programme_list": call(toxicity.list_programmes, "plant", "status"),
    "toxicity_programme_show": call(toxicity.get_programme, "code"),
    "toxicity_programme_status": call_negative(
        toxicity.set_programme_status, lambda r: r["status"] != "active", "actor", "code", "status"
    ),
    "toxicity_programme_limit": call(
        toxicity.set_programme_limit,
        "actor",
        "code",
        programme_tu_limit="tu_limit",
        programme_control_min_survival_pct="control_min_survival_pct",
    ),
    "toxicity_species": lambda store, args: ok(toxicity.species_catalogue()),
    "toxicity_test_add": call(
        toxicity_tests.create_test,
        "actor",
        "code",
        "programme",
        test_sampled_on="sampled_on",
        test_started_on="started_on",
        test_laboratory="laboratory",
        test_control_survival_pct="control_survival_pct",
        test_temperature_c="temperature_c",
        test_dissolved_oxygen_mg_l="dissolved_oxygen_mg_l",
        test_ph="ph",
    ),
    "toxicity_test_list": call(
        toxicity_tests.list_tests, "programme", "plant", "status", "since", "until"
    ),
    "toxicity_test_show": call_negative(
        toxicity_tests.get_test, lambda r: r["status"] == "voided", "code"
    ),
    "toxicity_test_void": call_negative(
        toxicity_tests.void_test,
        lambda r: r["status"] == "voided",
        "actor",
        "code",
        test_void_reason="reason",
    ),
    "toxicity_dilution_add": call(
        toxicity_tests.add_dilution,
        "actor",
        "test",
        dilution_effluent_pct="effluent_pct",
        dilution_replicates="replicates",
        dilution_mean_response="mean_response",
        dilution_sd_response="sd_response",
    ),
    "toxicity_dilution_list": call(toxicity_tests.list_dilutions, "test"),
    "toxicity_evaluate": call_negative(
        toxicity_evaluation.evaluate_test, lambda r: r["partial"] or not r["compliant"], "code"
    ),
    "toxicity_retest_add": call(
        toxicity_retests.create_retest,
        "actor",
        "code",
        "test",
        retest_requested_on="requested_on",
        retest_reason="reason",
        retest_owner="owner",
        retest_due_on="due_on",
    ),
    "toxicity_retest_list": call(toxicity_retests.list_retests, "plant", "status"),
    "toxicity_retest_show": call(toxicity_retests.get_retest, "code"),
    "toxicity_retest_status": call_negative(
        toxicity_retests.set_retest_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
        retest_due_on="due_on",
        retest_replacement_test_code="replacement_test",
        retest_completed_on="completed_on",
    ),
    "toxicity_compliance": call_negative(
        toxicity_programme_reports.programme_compliance,
        lambda r: r["partial"] or not r["compliant"],
        "programme",
        "as_of",
    ),
    "toxicity_history": call_negative(
        toxicity_programme_reports.programme_history,
        lambda r: r["partial"] or any(not t["compliant"] for t in r["tests"]),
        "programme",
    ),
    "toxicity_exceedances": call_negative(
        toxicity_reports.exceedance_tests, lambda r: int(r["count"]) > 0, "plant", "since", "until"
    ),
    "toxicity_invalid": call_negative(
        toxicity_reports.invalid_tests, lambda r: int(r["count"]) > 0, "plant", "since", "until"
    ),
    "toxicity_due": call_negative(
        toxicity_programme_reports.due_programmes,
        lambda r: bool(r["due"]),
        "plant",
        "as_of",
        "within_days",
    ),
    "toxicity_summary": call_negative(
        toxicity_reports.toxicity_summary,
        lambda r: (
            r["partial"]
            or int(r["exceedance_tests"]) > 0
            or int(r["invalid_tests"]) > 0
            or int(r["open_retests"]) > 0
        ),
        "plant",
        "since",
        "until",
    ),
    "toxicity_trend": call_negative(
        toxicity_reports.toxicity_trend,
        lambda r: (
            r["partial"]
            or any(
                int(m["exceedance_tests"]) > 0 or int(m["invalid_tests"]) > 0 for m in r["months"]
            )
        ),
        "plant",
    ),
    "toxicity_compare": call_negative(
        toxicity_reports.toxicity_compare, "partial", "since", "until"
    ),
    "toxicity_watchlist": call_negative(
        toxicity_programme_reports.toxicity_watchlist,
        lambda r: r["partial"] or bool(r["programmes"]),
        "as_of",
    ),
}
