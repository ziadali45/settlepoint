"""Analytical methods: validation bands, uncertainty, QC rules."""

from __future__ import annotations

import math

import pytest

from settlepoint import lab_method_reports, lab_method_studies, lab_methods, lab_uncertainty
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _method(store: Store) -> None:
    lab_methods.create_method(
        store,
        ACTOR,
        "M1",
        "NORTH",
        "Ammonia colorimetric",
        "ammonia_n",
        "colorimetry",
        0.05,
        10.0,
        0.5,
        method_last_reviewed_on="2025-01-01",
        method_review_interval_days=365,
    )


def test_method_registration_and_review(store: Store, plant: dict[str, object]) -> None:
    _method(store)
    method = lab_methods.get_method(store, "M1")
    assert method["method_group"] == "nutrients"
    assert method["unit"] == "mg/L"
    assert method["next_review_on"] == "2026-01-01"
    due = lab_method_studies.review_due(store, as_of="2026-02-01")
    assert due["overdue"] == 1
    assert due["methods"][0]["days_overdue"] == 31
    reviewed = lab_method_studies.review_method(store, ACTOR, "M1", "2026-02-10")
    assert reviewed["next_review_on"] == "2027-02-10"
    assert [row["code"] for row in lab_methods.list_methods(store, "NORTH")] == ["M1"]


def test_validation_bands_and_lifecycle_gates(store: Store, plant: dict[str, object]) -> None:
    _method(store)
    with pytest.raises(DomainError) as exc:
        lab_methods.set_method_status(store, ACTOR, "M1", "validated")
    assert exc.value.code == "conflict"
    linearity = lab_method_studies.record_study(
        store,
        ACTOR,
        "ST1",
        "M1",
        "2026-02-01",
        "linearity",
        study_slope=1.02,
        study_r_squared=0.999,
        study_replicates=6,
    )
    assert linearity["verdict"] == "pass"
    weak = lab_method_studies.record_study(
        store, ACTOR, "ST2", "M1", "2026-02-02", "linearity", study_slope=1.25, study_r_squared=0.98
    )
    assert weak["verdict"] == "fail"
    assert weak["problems"] == ["r_squared_below_minimum", "slope_outside_band"]
    limits = lab_method_studies.record_study(
        store, ACTOR, "ST3", "M1", "2026-02-03", "lod_loq", study_lod=0.01, study_loq=0.08
    )
    assert limits["problems"] == ["loq_above_reporting_limit"]
    recovery = lab_method_studies.record_study(
        store, ACTOR, "ST4", "M1", "2026-02-04", "recovery", study_recovery_pct=98.0
    )
    assert recovery["verdict"] == "pass"
    precision = lab_method_studies.record_study(
        store, ACTOR, "ST5", "M1", "2026-02-05", "precision", study_rsd_pct=14.0
    )
    assert precision["problems"] == ["rsd_above_maximum"]
    incomplete = lab_method_studies.record_study(
        store, ACTOR, "ST6", "M1", "2026-02-06", "recovery"
    )
    assert incomplete["verdict"] == "incomplete"
    assert lab_methods.set_method_status(store, ACTOR, "M1", "validated")["status"] == "validated"
    with pytest.raises(DomainError) as exc:
        lab_methods.set_method_status(store, ACTOR, "M1", "approved")
    assert exc.value.code == "conflict"
    lab_uncertainty.create_budget(store, ACTOR, "U1", "M1", "2026-02-07", 10.0)
    lab_uncertainty.add_component(store, ACTOR, "U1", "repeatability", "normal", 0.3)
    assert lab_methods.set_method_status(store, ACTOR, "M1", "approved")["status"] == "approved"


def test_uncertainty_root_sum_square_exact(store: Store, plant: dict[str, object]) -> None:
    _method(store)
    assert lab_uncertainty.standard_uncertainty("rectangular", math.sqrt(3.0)) == pytest.approx(1.0)
    assert lab_uncertainty.standard_uncertainty("triangular", math.sqrt(6.0)) == pytest.approx(1.0)
    lab_uncertainty.create_budget(store, ACTOR, "U1", "M1", "2026-02-01", 10.0)
    lab_uncertainty.add_component(store, ACTOR, "U1", "repeatability", "normal", 0.3)
    budget = lab_uncertainty.add_component(store, ACTOR, "U1", "calibration", "normal", 0.4)
    # sqrt(0.3^2 + 0.4^2) = 0.5 exactly; expanded k=2 gives 1.0.
    assert budget["combined_uncertainty"] == 0.5
    assert budget["expanded_uncertainty"] == 1.0
    assert budget["relative_expanded_pct"] == 10.0
    contributions = {c["name"]: c["variance_contribution_pct"] for c in budget["components"]}
    assert contributions == {"calibration": 64.0, "repeatability": 36.0}
    replaced = lab_uncertainty.add_component(store, ACTOR, "U1", "calibration", "normal", 0.0)
    assert replaced["combined_uncertainty"] == 0.3
    assert replaced["expanded_uncertainty"] == 0.6


def test_qc_rules_exact(store: Store, plant: dict[str, object]) -> None:
    evaluate = lab_uncertainty.evaluate_qc
    assert evaluate([0.1, 3.5]) == ("reject", ["1_3s"])
    assert evaluate([2.5, 2.6]) == ("reject", ["2_2s"])
    assert evaluate([2.5, -2.0]) == ("reject", ["R_4s"])
    assert evaluate([1.5, 1.4, 1.3, 1.2]) == ("reject", ["4_1s"])
    assert evaluate([0.5] * 10) == ("reject", ["10x"])
    assert evaluate([2.5]) == ("warning", ["1_2s"])
    assert evaluate([0.5, -0.5]) == ("accept", [])
    _method(store)
    first = lab_uncertainty.record_qc(store, ACTOR, "Q1", "M1", "2026-02-01", 11.25)
    assert first["z_score"] == 2.5
    assert first["verdict"] == "warning"
    second = lab_uncertainty.record_qc(store, ACTOR, "Q2", "M1", "2026-02-02", 11.3)
    assert second["z_score"] == 2.6
    assert second["rules"] == ["2_2s"]
    chart = lab_uncertainty.qc_chart(store, "M1")
    assert chart["warning_limits"] == [9.0, 11.0]
    assert chart["control_limits"] == [8.5, 11.5]
    assert chart["rejects"] == 1
    assert chart["warnings"] == 1


def test_method_summary_trend_compare(store: Store, plant: dict[str, object]) -> None:
    _method(store)
    lab_method_studies.record_study(
        store, ACTOR, "ST1", "M1", "2026-02-01", "recovery", study_recovery_pct=98.0
    )
    lab_method_studies.record_study(
        store, ACTOR, "ST2", "M1", "2026-02-02", "precision", study_rsd_pct=14.0
    )
    lab_uncertainty.record_qc(store, ACTOR, "Q1", "M1", "2026-02-03", 12.0)
    summary = lab_method_reports.method_summary(store, "NORTH", "2026-02-01", "2026-02-28")
    assert summary["validation_pass_pct"] == 50.0
    assert summary["qc_reject_pct"] == 100.0
    assert summary["overdue_reviews"] == 1
    trend = lab_method_reports.method_trend(store, "NORTH")
    assert trend["months"][0]["validation_pass_pct"] == 50.0
    assert trend["months"][0]["qc_rejects"] == 1
    compare = lab_method_reports.compare_methods(store, "2026-02-01", "2026-02-28")
    assert compare["best_validation"] == "NORTH"
