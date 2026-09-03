"""Data-quality audit: gaps surface as a coded worklist."""

from __future__ import annotations

from settlepoint import assets, billing, compliance_samples, data_quality, network
from settlepoint.store import Store
from tests.conftest import ACTOR


def _check(report: dict[str, object], name: str) -> dict[str, object]:
    checks = report["checks"]
    assert isinstance(checks, list)
    return next(check for check in checks if check["check"] == name)


def test_audit_finds_gaps(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "BLOWER1", "NORTH", "Blower 1", "blower")
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T09:00:00+00:00", ACTOR
    )
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 10.0, 0)
    report = data_quality.data_quality_report(store, as_of="2026-03-15")
    assert _check(report, "plants_without_recent_flow")["codes"] == ["NORTH"]
    assert _check(report, "samples_without_results")["codes"] == ["S1"]
    assert _check(report, "assets_without_condition_grade")["codes"] == ["BLOWER1"]
    assert _check(report, "catchments_without_population")["codes"] == ["NE"]
    assert report["checks_total"] == 8
    assert report["total_issues"] >= 4
    assert float(report["score_pct"]) < 100.0


def test_audit_stale_window_parameter(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 20000.0)
    fresh = data_quality.data_quality_report(store, as_of="2026-03-15", stale_days=30)
    assert _check(fresh, "plants_without_recent_flow")["passing"] is True
    strict = data_quality.data_quality_report(store, as_of="2026-03-15", stale_days=7)
    assert _check(strict, "plants_without_recent_flow")["codes"] == ["NORTH"]
    assert strict["stale_days"] == 7


def test_audit_clean_after_fixes(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-14", 20000.0)
    report = data_quality.data_quality_report(store, as_of="2026-03-15")
    assert _check(report, "plants_without_recent_flow")["passing"] is True
    assert report["score_pct"] == 100.0
    assert report["total_issues"] == 0
