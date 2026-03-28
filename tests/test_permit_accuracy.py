"""Forecast verification, accuracy aggregation and headroom reports."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from settlepoint import compliance, permit_accuracy, permit_percentile, permit_terms
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"
DAY = date(2026, 1, 1)


def _seed(store: Store, values: list[float], start: date, prefix: str) -> None:
    for index, value in enumerate(values):
        day = start + timedelta(days=7 * index)
        code = f"{prefix}{index}"
        compliance.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T09:00:00Z", "sam"
        )
        compliance.add_result(store, ACTOR, code, "bod5", value, "mg/L")


def _setup_run(store: Store, limit: float = 25.0, level: float = 20.0) -> None:
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", limit, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    _seed(store, [level] * 8, DAY, "OUT")
    # Eight weekly results end 2026-02-19; projection is the level.
    permit_percentile.create_run(store, ACTOR, "R1", "T1", as_of="2026-02-19")


def test_verdict_thresholds() -> None:
    assert permit_accuracy.verdict_for(20.0) == "accurate"
    assert permit_accuracy.verdict_for(-20.0) == "accurate"
    assert permit_accuracy.verdict_for(20.01) == "under_forecast"
    assert permit_accuracy.verdict_for(-45.0) == "over_forecast"
    assert permit_accuracy.verdict_for(None) == "insufficient_data"


def test_verify_accurate_run(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    # Actuals after as_of: 18, 20, 22 -> empirical p95 = 21.8,
    # error +1.8 on a 20.0 projection = +9.0%, inside 20%.
    _seed(store, [18.0, 20.0, 22.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["actual_percentile"] == pytest.approx(21.8)
    assert verified["actual_median"] == pytest.approx(20.0)
    assert verified["actual_max"] == pytest.approx(22.0)
    assert verified["error_value"] == pytest.approx(1.8)
    assert verified["pct_error"] == pytest.approx(9.0)
    assert verified["within_20pct"] == 1
    assert verified["verdict"] == "accurate"
    assert verified["window_start"] == "2026-02-20"
    assert permit_percentile.get_run(store, "R1")["status"] == "verified"
    with pytest.raises(DomainError, match="already verified"):
        permit_accuracy.verify_run(store, ACTOR, "V2", "R1", "2026-03-20")


def test_verify_under_forecast(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    # Actuals 30, 30, 30: p95 30, error +10 on 20 = +50%.
    _seed(store, [30.0, 30.0, 30.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["pct_error"] == pytest.approx(50.0)
    assert verified["within_20pct"] == 0
    assert verified["verdict"] == "under_forecast"


def test_verify_insufficient_actuals(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    _seed(store, [30.0], date(2026, 2, 26), "ACT")
    verified = permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    assert verified["results_used"] == 1
    assert verified["actual_percentile"] == pytest.approx(30.0)
    assert verified["pct_error"] is None
    assert verified["verdict"] == "insufficient_data"


def test_verify_rejects_early_and_superseded(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    with pytest.raises(DomainError, match="verified_on"):
        permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-02-19")
    permit_percentile.supersede_run(store, ACTOR, "R1")
    with pytest.raises(DomainError, match="superseded"):
        permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")


def _seed_parameter(
    store: Store, parameter: str, values: list[float], start: date, prefix: str
) -> None:
    for index, value in enumerate(values):
        day = start + timedelta(days=7 * index)
        code = f"{prefix}{index}"
        compliance.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T10:00:00Z", "sam"
        )
        compliance.add_result(store, ACTOR, code, parameter, value, "mg/L")


def test_accuracy_summary_bias_and_mape(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store)
    _seed(store, [18.0, 20.0, 22.0], date(2026, 2, 26), "ACT")
    permit_accuracy.verify_run(store, ACTOR, "V1", "R1", "2026-03-20")
    # Second determinand: projected 10, actual p95 15 -> +50% error.
    permit_terms.create_term(store, ACTOR, "T2", "P1", "tss", 35.0, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T2", "active")
    _seed_parameter(store, "tss", [10.0] * 8, DAY, "TSS")
    permit_percentile.create_run(store, ACTOR, "R2", "T2", as_of="2026-02-19")
    _seed_parameter(store, "tss", [15.0, 15.0, 15.0], date(2026, 2, 26), "TSSA")
    permit_accuracy.verify_run(store, ACTOR, "V2", "R2", "2026-03-20")
    summary = permit_accuracy.accuracy_summary(store)
    # Errors +9% and +50%: bias and MAPE both 29.5, one of two hit.
    assert summary["verifications"] == 2
    assert summary["scored"] == 2
    assert summary["bias_pct"] == pytest.approx(29.5)
    assert summary["mape_pct"] == pytest.approx(29.5)
    assert summary["within_20pct"] == 1
    assert summary["within_20pct_rate"] == pytest.approx(50.0)
    assert summary["verdicts"]["accurate"] == 1
    assert summary["verdicts"]["under_forecast"] == 1
    by_parameter = {row["parameter"]: row for row in summary["by_parameter"]}
    assert by_parameter["bod5"]["mape_pct"] == pytest.approx(9.0)
    assert by_parameter["tss"]["bias_pct"] == pytest.approx(50.0)
    assert summary["partial"] is False


def test_headroom_and_risk_register(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store, limit=25.0, level=22.5)
    report = permit_accuracy.headroom_report(store, as_of="2026-03-01")
    assert len(report["entries"]) == 1
    entry = report["entries"][0]
    assert entry["term_code"] == "T1"
    assert entry["projected_value"] == pytest.approx(22.5)
    assert entry["headroom_pct"] == pytest.approx(10.0)
    assert entry["alert_threshold_value"] == pytest.approx(21.25)
    assert entry["risk_band"] == "high"
    assert report["tightest"]["term_code"] == "T1"
    register = permit_accuracy.risk_register(store, as_of="2026-03-01")
    assert register["permits"][0]["permit_code"] == "P1"
    assert register["permits"][0]["risk_band"] == "high"
    assert register["permits"][0]["projected_ratio"] == pytest.approx(0.9)
    assert register["permits"][0]["band_counts"]["high"] == 1
    assert "worst of 1" in register["permits"][0]["basis"]


def test_headroom_without_run_is_partial(store: Store, plant: dict[str, object]) -> None:
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", 25.0, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    report = permit_accuracy.headroom_report(store, as_of="2026-03-01")
    assert report["entries"][0]["run_code"] is None
    assert report["entries"][0]["risk_band"] == "unknown"
    assert report["partial"] is True


def test_alert_acknowledge_resolve(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store, limit=25.0, level=22.5)
    permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19", alert_code="A1")
    open_alerts = permit_accuracy.list_alerts(store, status="open")
    assert [row["code"] for row in open_alerts] == ["A1"]
    acknowledged = permit_accuracy.set_alert_status(
        store, ACTOR, "A1", "acknowledged", "2026-02-20", "investigating"
    )
    assert acknowledged["acknowledged_by"] == ACTOR
    assert acknowledged["acknowledged_on"] == "2026-02-20"
    resolved = permit_accuracy.set_alert_status(store, ACTOR, "A1", "resolved", "2026-02-25")
    assert resolved["resolved_on"] == "2026-02-25"
    with pytest.raises(DomainError):
        permit_accuracy.set_alert_status(store, ACTOR, "A1", "acknowledged", "2026-02-26")
    assert permit_accuracy.list_alerts(store, level="watch")[0]["code"] == "A1"


def test_alert_summary_counts(store: Store, plant: dict[str, object]) -> None:
    _setup_run(store, limit=25.0, level=22.5)
    permit_percentile.create_run(store, ACTOR, "R2", "T1", as_of="2026-02-19", alert_code="A1")
    summary = permit_accuracy.alert_summary(store)
    assert summary["alerts"] == 1
    assert summary["open"] == 1
    assert summary["by_level"] == {"watch": 1, "warning": 0, "critical": 0}
    assert summary["by_status"] == {"open": 1, "acknowledged": 0, "resolved": 0}
    assert summary["oldest_open"] == {"code": "A1", "raised_on": "2026-02-19"}
    assert permit_accuracy.alert_summary(store, "SOUTH")["partial"] is True
