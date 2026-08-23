"""Flow meters: derived check results, drift and correction."""

from __future__ import annotations

import pytest

from settlepoint import flow_meter_reports, flow_meters
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def meter(store: Store, plant: dict[str, object]) -> Store:
    flow_meters.create_meter(
        store,
        ACTOR,
        "FM1",
        "NORTH",
        "Inlet meter",
        "electromagnetic",
        2000.0,
        accuracy_pct=2.0,
        calibration_interval_days=180,
    )
    return store


def test_check_result_derives_from_accuracy(meter: Store) -> None:
    passed = flow_meters.record_check(
        meter, ACTOR, "C1", "FM1", "2026-01-15", 1000.0, 1010.0, check_kind="calibration"
    )
    assert passed["result"] == "pass"
    assert passed["error_pct"] == pytest.approx(1.0)
    assert passed["next_due_on"] == "2026-07-14"
    adjusted = flow_meters.record_check(meter, ACTOR, "C2", "FM1", "2026-02-15", 1000.0, 1030.0)
    assert adjusted["result"] == "adjusted"
    failed = flow_meters.record_check(meter, ACTOR, "C3", "FM1", "2026-03-15", 1000.0, 1080.0)
    assert failed["result"] == "fail"
    assert flow_meters.get_meter(meter, "FM1")["status"] == "suspect"


def test_suspect_meter_needs_passing_check(meter: Store) -> None:
    flow_meters.record_check(meter, ACTOR, "C1", "FM1", "2026-01-15", 1000.0, 1100.0)
    with pytest.raises(DomainError):
        flow_meters.set_status(meter, ACTOR, "FM1", "in_service")
    flow_meters.record_check(meter, ACTOR, "C2", "FM1", "2026-01-20", 1000.0, 1005.0)
    assert flow_meters.set_status(meter, ACTOR, "FM1", "in_service")["status"] == "in_service"


def test_reference_beyond_range_refused(meter: Store) -> None:
    with pytest.raises(DomainError):
        flow_meters.record_check(meter, ACTOR, "C1", "FM1", "2026-01-15", 3000.0, 3000.0)


def test_due_list_includes_never_calibrated(meter: Store) -> None:
    due = flow_meter_reports.due_meters(meter, "NORTH", "2026-03-01")
    assert due["due"][0]["due_state"] == "never_calibrated"
    flow_meters.record_check(
        meter, ACTOR, "C1", "FM1", "2025-06-01", 1000.0, 1000.0, check_kind="calibration"
    )
    due = flow_meter_reports.due_meters(meter, "NORTH", "2026-03-01")
    assert due["due"][0]["due_state"] == "overdue"
    assert due["overdue"] == 1


def test_correction_uses_median_error(meter: Store) -> None:
    for index, reading in enumerate((1020.0, 1030.0, 1200.0), start=1):
        flow_meters.record_check(
            meter, ACTOR, f"C{index}", "FM1", f"2026-0{index}-15", 1000.0, reading
        )
    factor = flow_meter_reports.correction_factor(meter, "FM1")
    assert factor["median_error_pct"] == pytest.approx(3.0)
    assert factor["correction_factor"] == pytest.approx(100.0 / 103.0, abs=1e-6)
    corrected = flow_meter_reports.corrected_total(meter, "FM1", 103000.0, 30.0)
    assert corrected["corrected_m3"] == pytest.approx(100000.0)
    assert corrected["uncertainty_m3"] == pytest.approx(2000.0)


def test_drift_projection(meter: Store) -> None:
    assert flow_meter_reports.drift_report(meter, "FM1")["partial"] is True
    flow_meters.record_check(meter, ACTOR, "C1", "FM1", "2025-01-15", 1000.0, 1000.0)
    flow_meters.record_check(meter, ACTOR, "C2", "FM1", "2026-01-15", 1000.0, 1010.0)
    drift = flow_meter_reports.drift_report(meter, "FM1")
    assert drift["drift_pct_per_year"] == pytest.approx(1.0, abs=0.01)
    assert drift["projected_limit_on"] is not None
    assert drift["already_beyond_accuracy"] is False


def test_summary_names_suspect_and_uncalibrated(meter: Store) -> None:
    flow_meters.create_meter(meter, ACTOR, "FM2", "NORTH", "Outlet", "flume", 1500.0)
    flow_meters.record_check(meter, ACTOR, "C1", "FM1", "2026-01-15", 1000.0, 1100.0)
    summary = flow_meter_reports.meter_summary(meter, "NORTH")
    assert summary["meters"] == 2
    assert summary["suspect"] == ["FM1"]
    assert set(summary["never_calibrated"]) == {"FM1", "FM2"}
    assert summary["worst_latest_error_pct"] == pytest.approx(10.0)
