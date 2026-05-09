"""Edge and refusal paths for hydraulic calibration modules."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import (
    hydro_cal,
    hydro_cal_adjustments,
    hydro_cal_metrics,
    hydro_cal_reports,
    network,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]
GOOD = ((10.0, 11.0), (30.0, 29.0), (50.0, 52.0), (30.0, 28.0), (12.0, 13.0))
BAD = ((10.0, 20.0), (30.0, 60.0), (50.0, 100.0), (30.0, 60.0), (12.0, 24.0))


def seed_catchment(store: Store, code: str = "NE", population: int = 10000) -> Row:
    return network.create_catchment(store, ACTOR, code, "NORTH", code, 100.0, population)


def seed_model(
    store: Store,
    code: str = "M1",
    version: str = "v1",
    catchment: str = "NE",
    infiltration: float = 2.0,
) -> Row:
    return hydro_cal.create_model(
        store,
        ACTOR,
        code,
        catchment,
        "Model",
        version,
        "SWMM",
        "assumed",
        0.013,
        infiltration,
        0.65,
        "2026-01-15",
        model_recal_interval_days=365,
    )


def seed_event(
    store: Store,
    code: str = "CAL1",
    model: str = "M1",
    kind: str = "calibration",
    series: tuple[tuple[float, float], ...] = GOOD,
    started: str = "2026-02-01",
    accept: bool = True,
) -> Row:
    event = hydro_cal.create_event(
        store, ACTOR, code, model, kind, "MON1", "flow", started, started
    )
    for index, (observed, modelled) in enumerate(series):
        hydro_cal.add_point(store, ACTOR, code, f"{started}T{index:02d}:00:00Z", observed, modelled)
    if accept:
        event = hydro_cal.accept_event(store, ACTOR, code)
    return event


@pytest.fixture()
def catchment(store: Store, plant: Row) -> Row:
    return seed_catchment(store)


def test_model_creation_refusals_and_retire_from_draft(store: Store, catchment: Row) -> None:
    seed_model(store)
    with pytest.raises(DomainError) as duplicate_code:
        seed_model(store, version="v2")
    assert duplicate_code.value.code == "duplicate"
    assert "M1" in str(duplicate_code.value)
    with pytest.raises(DomainError) as infiltration:
        seed_model(store, code="M2", version="v2", infiltration=100.1)
    assert infiltration.value.code == "invalid_input"
    assert "infiltration_mm_day" in str(infiltration.value)
    # The stated ceiling itself is accepted, not clamped or refused.
    at_ceiling = seed_model(store, code="M2", version="v2", infiltration=100.0)
    assert at_ceiling["infiltration_mm_day"] == 100.0
    seed_catchment(store, "SW", 4000)
    network.set_catchment_status(store, ACTOR, "SW", "decommissioned")
    with pytest.raises(DomainError) as decommissioned:
        seed_model(store, code="M3", catchment="SW")
    assert decommissioned.value.code == "conflict"
    assert "SW is decommissioned" in str(decommissioned.value)
    # Retiring straight from draft never touches an incumbent.
    retired = hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    assert retired["status"] == "retired"
    assert hydro_cal.active_model(store, "NE") is None


def test_event_creation_and_freeze_refusals(store: Store, catchment: Row) -> None:
    seed_model(store)
    with pytest.raises(DomainError) as backwards:
        hydro_cal.create_event(
            store, ACTOR, "EV1", "M1", "calibration", "MON1", "flow", "2026-02-02", "2026-02-01"
        )
    assert backwards.value.code == "invalid_input"
    assert "ended_on" in str(backwards.value)
    seed_event(store)
    with pytest.raises(DomainError) as duplicate_event:
        hydro_cal.create_event(
            store, ACTOR, "CAL1", "M1", "verification", "MON1", "flow", "2026-03-01", "2026-03-01"
        )
    assert duplicate_event.value.code == "duplicate"
    with pytest.raises(DomainError) as reaccept:
        hydro_cal.accept_event(store, ACTOR, "CAL1")
    assert reaccept.value.code == "conflict"
    assert "is accepted" in str(reaccept.value)
    voided = hydro_cal.void_event(store, ACTOR, "CAL1", "logger drift")
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "logger drift"
    with pytest.raises(DomainError) as revoid:
        hydro_cal.void_event(store, ACTOR, "CAL1", "again")
    assert revoid.value.code == "conflict"
    assert "already voided" in str(revoid.value)
    seed_model(store, code="M2", version="v2")
    hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    with pytest.raises(DomainError) as retired_model:
        hydro_cal.create_event(
            store, ACTOR, "EV2", "M2", "calibration", "MON1", "flow", "2026-03-01", "2026-03-01"
        )
    assert retired_model.value.code == "conflict"
    assert "M2 is retired" in str(retired_model.value)


def test_series_metrics_degenerate_series() -> None:
    # One point: no correlation, no variance, so NSE/KGE undefined.
    single = hydro_cal_metrics.series_metrics([10.0], [12.0])
    assert single["bias"] == 2.0
    assert single["nse"] is None
    assert single["r_squared"] is None
    assert single["kge"] is None
    assert single["pbias_pct"] == 20.0
    assert single["within_10pct_pct"] == 0.0
    # All-zero observed: ratios against zero volume are undefined,
    # and no point is eligible for the within-10% share.
    zeros = hydro_cal_metrics.series_metrics([0.0, 0.0, 0.0], [1.0, 2.0, 3.0])
    assert zeros["mean_observed"] == 0.0
    assert zeros["bias"] == 2.0
    assert zeros["pbias_pct"] is None
    assert zeros["rmse_pct_of_mean"] is None
    assert zeros["peak_error_pct"] is None
    assert zeros["volume_ratio"] is None
    assert zeros["within_10pct_pct"] is None
    # Zero observed mean with real spread: perfect fit and r2, but
    # KGE's bias ratio divides by that mean, so KGE is undefined.
    signed = hydro_cal_metrics.series_metrics([-10.0, 10.0], [-10.0, 10.0])
    assert signed["nse"] == 1.0
    assert signed["r_squared"] == 1.0
    assert signed["kge"] is None
    assert signed["pbias_pct"] is None
    # Constant observed against varying modelled: no correlation.
    constant = hydro_cal_metrics.series_metrics([10.0, 10.0, 10.0], [9.0, 10.0, 11.0])
    assert constant["r_squared"] is None
    assert constant["kge"] is None
    assert constant["bias"] == 0.0


def adjust(
    store: Store,
    code: str,
    model: str = "M1",
    parameter: str = "roughness_n",
    scope: str = "catchment",
    before: float = 0.013,
    after: float = 0.015,
    event_code: str | None = None,
    scope_ref: str = "",
) -> Row:
    return hydro_cal_adjustments.create_adjustment(
        store,
        ACTOR,
        code,
        model,
        parameter,
        scope,
        before,
        after,
        "edge case",
        "2026-02-10",
        adjustment_event_code=event_code,
        adjustment_scope_ref=scope_ref,
    )


def test_infiltration_adjustment_allows_zero(store: Store, catchment: Row) -> None:
    seed_model(store)
    # Infiltration is the zero-allowed parameter: sealing the
    # catchment to 0 mm/day is a real proposal, capped at 100.
    proposed = adjust(store, "ADJ1", parameter="infiltration_mm_day", before=2.0, after=0.0)
    assert proposed["unit"] == "mm/day"
    assert proposed["change"] == -2.0
    assert proposed["change_pct"] == -100.0
    hydro_cal_adjustments.set_adjustment_status(store, ACTOR, "ADJ1", "applied")
    assert hydro_cal.get_model(store, "M1")["infiltration_mm_day"] == 0.0
    # Rising from zero has no meaningful percentage change.
    reopened = adjust(store, "ADJ2", parameter="infiltration_mm_day", before=0.0, after=1.5)
    assert reopened["change"] == 1.5
    assert reopened["change_pct"] is None
    with pytest.raises(DomainError) as over_cap:
        adjust(store, "ADJ3", parameter="infiltration_mm_day", before=0.0, after=100.1)
    assert over_cap.value.code == "invalid_input"
    assert "after_value" in str(over_cap.value)


def test_adjustment_refusals(store: Store, catchment: Row) -> None:
    seed_model(store)
    seed_model(store, code="M2", version="v2")
    seed_event(store, code="CAL1")
    seed_event(store, code="OTHER", model="M2", started="2026-02-02")
    seed_event(store, code="PENDING", started="2026-02-03", accept=False)
    with pytest.raises(DomainError) as scoped_ref:
        adjust(store, "ADJ1", scope_ref="NE-UPPER")
    assert scoped_ref.value.code == "invalid_input"
    assert "scope_ref" in str(scoped_ref.value)
    with pytest.raises(DomainError) as unchanged:
        adjust(store, "ADJ1", after=0.013)
    assert unchanged.value.code == "invalid_input"
    assert "must differ" in str(unchanged.value)
    adjust(store, "ADJ1", event_code="CAL1")
    with pytest.raises(DomainError) as duplicate_code:
        adjust(store, "ADJ1")
    assert duplicate_code.value.code == "duplicate"
    with pytest.raises(DomainError) as wrong_model:
        adjust(store, "ADJ2", event_code="OTHER")
    assert wrong_model.value.code == "invalid_input"
    assert "different model" in str(wrong_model.value)
    with pytest.raises(DomainError) as not_accepted:
        adjust(store, "ADJ2", event_code="PENDING")
    assert not_accepted.value.code == "conflict"
    assert "not accepted" in str(not_accepted.value)
    hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    with pytest.raises(DomainError) as retired:
        adjust(store, "ADJ3", model="M2")
    assert retired.value.code == "conflict"
    assert "M2 is retired" in str(retired.value)


def test_recalibration_refusals(store: Store, catchment: Row) -> None:
    seed_model(store)
    seed_model(store, code="M2", version="v2")
    seed_event(store, code="CAL1")
    seed_event(store, code="OTHER", model="M2", started="2026-02-02")
    task = hydro_cal_adjustments.create_recalibration(
        store, ACTOR, "REC1", "M1", "2026-05-01", "interval", "sam"
    )
    assert task["status"] == "open"
    with pytest.raises(DomainError) as duplicate_code:
        hydro_cal_adjustments.create_recalibration(
            store, ACTOR, "REC1", "M1", "2026-06-01", "interval", "sam"
        )
    assert duplicate_code.value.code == "duplicate"
    with pytest.raises(DomainError) as wrong_model:
        hydro_cal_adjustments.set_recalibration_status(
            store, ACTOR, "REC1", "complete", recal_completion_event_code="OTHER"
        )
    assert wrong_model.value.code == "invalid_input"
    assert "different model" in str(wrong_model.value)
    # Only completion may carry an event or a completion date.
    with pytest.raises(DomainError) as early_date:
        hydro_cal_adjustments.set_recalibration_status(
            store, ACTOR, "REC1", "scheduled", recal_completed_on="2026-05-02"
        )
    assert early_date.value.code == "invalid_input"
    assert "only completion" in str(early_date.value)
    scheduled = hydro_cal_adjustments.set_recalibration_status(store, ACTOR, "REC1", "scheduled")
    assert scheduled["status"] == "scheduled"
    assert scheduled["completed_on"] is None
    hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    with pytest.raises(DomainError) as retired:
        hydro_cal_adjustments.create_recalibration(
            store, ACTOR, "REC2", "M2", "2026-06-01", "interval", "sam"
        )
    assert retired.value.code == "conflict"
    assert "M2 is retired" in str(retired.value)


def test_confidence_problems_without_calibration(store: Store, catchment: Row) -> None:
    seed_model(store)
    confidence = hydro_cal_reports.model_confidence(store, "M1", "2026-06-01")
    assert confidence["problems"] == ["no_accepted_calibration"]
    assert confidence["grade"] == "ungraded"
    assert confidence["provisional"] is True
    assert confidence["partial"] is True
    assert confidence["last_calibration_on"] is None
    # Clock runs from the build date when nothing is accepted yet.
    assert confidence["recalibration_due_on"] == "2027-01-15"
    seed_catchment(store, "SW", 4000)
    no_active = hydro_cal_reports.catchment_confidence(store, "SW", "2026-06-01")
    assert no_active["model_code"] is None
    assert no_active["grade"] == "ungraded"
    assert no_active["confidence"] == "no_active_model"
    assert no_active["problems"] == ["no_active_model"]
    assert no_active["partial"] is True


def test_confidence_verification_collapse_and_overdue_task(store: Store, catchment: Row) -> None:
    seed_model(store)
    hydro_cal.set_model_status(store, ACTOR, "M1", "active")
    seed_event(store, code="CAL1")
    # Verification modelled at double the observed flow throughout.
    seed_event(store, code="VER1", kind="verification", series=BAD, started="2026-03-01")
    hydro_cal_adjustments.create_recalibration(
        store, ACTOR, "REC1", "M1", "2026-05-01", "verification_failure", "sam"
    )
    confidence = hydro_cal_reports.model_confidence(store, "M1", "2026-06-01")
    assert confidence["calibration"]["grade"] == "A"
    assert confidence["verification"]["grade"] == "E"
    assert confidence["verification"]["flow"]["pbias_pct"] == 100.0
    assert confidence["grade"] == "E"
    assert confidence["problems"] == [
        "verification_grade_low",
        "verification_worse_than_calibration",
        "recalibration_task_overdue",
    ]
    assert confidence["open_recalibrations"] == 1
    assert confidence["overdue_recalibrations"] == 1
    # The interval clock itself is not overdue, yet the overdue
    # task alone still puts the model on the due list.
    assert confidence["recalibration_overdue"] is False
    due = hydro_cal_reports.due_models(store, as_of="2026-06-01")
    assert due["count"] == 1
    assert due["overdue"] == 0
    assert due["due"][0]["model_code"] == "M1"


def test_compare_models_falls_back_to_calibration_nse(store: Store, catchment: Row) -> None:
    seed_model(store)
    hydro_cal.set_model_status(store, ACTOR, "M1", "active")
    seed_event(store, code="CAL1")
    seed_catchment(store, "SW", 4000)
    seed_model(store, code="M2", catchment="SW")
    hydro_cal.set_model_status(store, ACTOR, "M2", "active")
    compared = hydro_cal_reports.compare_models(store, "2026-06-01")
    # Neither model has verification: ranking uses calibration NSE
    # where it exists and sinks the evidence-free model last.
    assert [row["model_code"] for row in compared["models"]] == ["M1", "M2"]
    assert compared["best_model"] == "M1"
    assert compared["worst_model"] == "M2"
    assert compared["models"][0]["verification"]["flow"]["nse"] is None
    assert compared["models"][0]["calibration"]["flow"]["nse"] is not None
    assert compared["models"][1]["grade"] == "ungraded"
    assert compared["partial"] is False
