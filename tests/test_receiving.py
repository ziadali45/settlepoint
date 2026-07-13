"""Receiving-water sites, limits, readings and impact."""

from __future__ import annotations

import pytest

from settlepoint import receiving, receiving_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def river(store: Store, plant: dict[str, object]) -> Store:
    receiving.create_site(store, ACTOR, "UP1", "NORTH", "Upstream", "River Test", -500.0)
    receiving.create_site(store, ACTOR, "DN1", "NORTH", "Near downstream", "River Test", 1000.0)
    receiving.create_site(store, ACTOR, "DN2", "NORTH", "Far downstream", "River Test", 3000.0)
    receiving.set_limit(store, ACTOR, "LIM1", "DN1", "bod5", 6.0, "max", "2026-01-01")
    receiving.set_limit(store, ACTOR, "LIM2", "DN1", "bod5", 4.0, "max", "2026-03-01")
    receiving.set_limit(store, ACTOR, "LIM3", "DN1", "dissolved_oxygen", 5.0, "min", "2026-01-01")
    receiving.record_reading(store, ACTOR, "R1", "UP1", "2026-03-01T09:00:00Z", "bod5", 2.0, "mg/L")
    receiving.record_reading(store, ACTOR, "R2", "UP1", "2026-04-01T09:00:00Z", "bod5", 4.0, "mg/L")
    receiving.record_reading(store, ACTOR, "R3", "DN1", "2026-02-01T09:00:00Z", "bod5", 5.0, "mg/L")
    receiving.record_reading(store, ACTOR, "R4", "DN1", "2026-03-01T09:00:00Z", "bod5", 5.0, "mg/L")
    receiving.record_reading(store, ACTOR, "R5", "DN1", "2026-04-01T09:00:00Z", "bod5", 7.0, "mg/L")
    receiving.record_reading(
        store,
        ACTOR,
        "R6",
        "DN1",
        "2026-03-01T10:00:00Z",
        "dissolved_oxygen",
        4.0,
        "mg/L",
        method="probe",
    )
    receiving.record_reading(store, ACTOR, "R7", "DN2", "2026-03-01T09:00:00Z", "bod5", 3.0, "mg/L")
    return store


def test_sites_positions_and_status(river: Store) -> None:
    sites = receiving.list_sites(river, "NORTH")
    assert [site["code"] for site in sites] == ["UP1", "DN1", "DN2"]
    assert [site["position"] for site in sites] == ["upstream", "downstream", "downstream"]
    assert receiving.get_site(river, "DN1")["readings"] == 4
    assert receiving.get_site(river, "DN1")["latest_sampled_at"] == "2026-04-01T09:00:00Z"
    assert receiving.set_status(river, ACTOR, "DN2", "inactive")["status"] == "inactive"
    with pytest.raises(DomainError):
        receiving.set_status(river, ACTOR, "DN2", "inactive")
    with pytest.raises(DomainError):
        receiving.record_reading(
            river, ACTOR, "R8", "DN2", "2026-05-01T09:00:00Z", "bod5", 1.0, "mg/L"
        )


def test_limit_in_force_and_verdicts(river: Store) -> None:
    readings = {row["code"]: row for row in receiving.list_readings(river, "DN1")}
    assert readings["R3"]["limit_code"] == "LIM1"
    assert readings["R3"]["compliant"] is True
    assert readings["R4"]["limit_code"] == "LIM2"
    assert readings["R4"]["problems"] == ["above_limit"]
    assert readings["R6"]["direction"] == "min"
    assert readings["R6"]["problems"] == ["below_limit"]
    assert [limit["code"] for limit in receiving.list_limits(river, "DN1", "bod5")] == [
        "LIM1",
        "LIM2",
    ]


def test_site_summary_exact(river: Store) -> None:
    summary = receiving_reports.site_summary(river, "DN1")
    assert summary["readings"] == 4
    assert summary["exceedances"] == 3
    assert summary["exceedance_pct"] == pytest.approx(75.0)
    assert sorted(summary["exceedance_codes"]) == ["R4", "R5", "R6"]
    bod = summary["parameters"]["bod5"]
    assert bod["mean"] == pytest.approx(5.667)
    assert bod["max"] == pytest.approx(7.0)
    assert bod["exceedances"] == 2
    assert bod["exceedance_pct"] == pytest.approx(66.7)
    assert summary["parameters"]["dissolved_oxygen"]["mean"] == pytest.approx(4.0)
    assert summary["partial"] is False


def test_impact_trend_and_compare(river: Store) -> None:
    impact = receiving_reports.impact(river, "NORTH", "bod5")
    assert impact["upstream_mean"] == pytest.approx(3.0)
    assert impact["downstream_mean"] == pytest.approx(5.0)
    assert impact["delta"] == pytest.approx(2.0)
    assert impact["delta_pct"] == pytest.approx(66.7)
    assert impact["deterioration"] is True
    assert impact["partial"] is False
    trend = receiving_reports.trend(river, "DN1")
    assert [(m["month"], m["readings"], m["exceedances"]) for m in trend["months"]] == [
        ("2026-02", 1, 0),
        ("2026-03", 2, 2),
        ("2026-04", 1, 1),
    ]
    assert trend["months"][0]["parameters"]["bod5"]["mean"] == pytest.approx(5.0)
    compared = receiving_reports.compare_sites(river, "bod5", "NORTH")
    assert [site["site_code"] for site in compared["sites"]] == ["DN2", "UP1", "DN1"]
    assert compared["best_site"] == "DN2"
    assert compared["partial"] is False


def test_validation_errors(river: Store) -> None:
    with pytest.raises(DomainError):
        receiving.create_site(river, ACTOR, "UP1", "NORTH", "Again", "River Test", 0.0)
    with pytest.raises(DomainError):
        receiving.create_site(river, None, "XX1", "NORTH", "No actor", "River Test", 0.0)
    with pytest.raises(DomainError):
        receiving.record_reading(
            river, ACTOR, "R9", "DN1", "2026-05-01T09:00:00Z", "bod5", 1.0, "NTU"
        )
    with pytest.raises(DomainError):
        receiving.record_reading(
            river, ACTOR, "R9", "DN1", "2026-05-01T09:00:00Z", "ph", 15.0, "pH"
        )
    with pytest.raises(DomainError):
        receiving.set_limit(river, ACTOR, "LIM9", "DN1", "bod5", 1.0, "sideways", "2026-01-01")
    empty = receiving_reports.site_summary(river, "DN2", since="2027-01-01T00:00:00Z")
    assert empty["partial"] is True
    assert empty["exceedance_pct"] is None


def test_receiving_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "receiving",
        "add",
        "UP1",
        "--plant",
        "NORTH",
        "Upstream",
        "River Test",
        "--distance-downstream-m",
        "-500",
    )
    cli_ok(
        "receiving",
        "add",
        "DN1",
        "--plant",
        "NORTH",
        "Downstream",
        "River Test",
        "--distance-downstream-m",
        "1000",
    )
    assert cli_ok("receiving", "show", "UP1")["position"] == "upstream"
    assert len(cli_ok("receiving", "list", "--plant", "NORTH")) == 2
    cli_ok(
        "receiving",
        "limit-add",
        "LIM1",
        "DN1",
        "bod5",
        "--limit-value",
        "4",
        "--effective-from",
        "2026-01-01",
    )
    assert len(cli_ok("receiving", "limits", "--site", "DN1")) == 1
    cli_ok(
        "receiving",
        "record",
        "R1",
        "UP1",
        "--sampled-at",
        "2026-03-01T09:00:00Z",
        "bod5",
        "--value",
        "2",
        "--unit",
        "mg/L",
    )
    code, reading = cli(
        "receiving",
        "record",
        "R2",
        "DN1",
        "--sampled-at",
        "2026-03-01T09:00:00Z",
        "bod5",
        "--value",
        "6",
        "--unit",
        "mg/L",
    )
    assert code == 1
    assert reading["exceedance"] is True
    assert len(cli_ok("receiving", "readings", "DN1")) == 1
    code, summary = cli("receiving", "summary", "DN1")
    assert code == 1
    assert summary["exceedances"] == 1
    code, impact = cli("receiving", "impact", "--plant", "NORTH", "bod5")
    assert code == 1
    assert impact["delta"] == 4.0
    assert impact["deterioration"] is True
    trend = cli_ok("receiving", "trend", "DN1")
    assert trend["months"][0]["month"] == "2026-03"
    compared = cli_ok("receiving", "compare", "--parameter", "bod5", "--plant", "NORTH")
    assert compared["best_site"] == "UP1"
    assert cli_ok("receiving", "status", "DN1", "inactive")["status"] == "inactive"
