"""Odour complaints: lifecycle, hotspots, response times."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import odour
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    odour.create_complaint(
        store,
        ACTOR,
        "OC1",
        "NORTH",
        "2026-03-01T18:00:00Z",
        complainant="Mrs Hart",
        location="Mill Lane",
        source="sludge_handling",
        intensity=4,
        wind_direction="SW",
    )
    odour.create_complaint(
        store,
        ACTOR,
        "OC2",
        "NORTH",
        "2026-03-02T19:00:00Z",
        complainant="Mrs Hart",
        source="sludge_handling",
        intensity=5,
        wind_direction="SW",
    )
    odour.create_complaint(
        store,
        ACTOR,
        "OC3",
        "NORTH",
        "2026-03-03T07:00:00Z",
        complainant="Mr Iqbal",
        source="inlet_works",
        intensity=2,
        wind_direction="calm",
    )


def test_complaint_validation(store: Store, seeded: None) -> None:
    assert [c["code"] for c in odour.list_complaints(store, "NORTH")] == ["OC3", "OC2", "OC1"]
    assert len(odour.list_complaints(store, source="sludge_handling")) == 2
    with pytest.raises(DomainError):
        odour.create_complaint(store, ACTOR, "OC1", "NORTH", "2026-03-04T00:00:00Z")
    with pytest.raises(DomainError, match="intensity"):
        odour.create_complaint(store, ACTOR, "OC9", "NORTH", "2026-03-04T00:00:00Z", intensity=6)
    with pytest.raises(DomainError, match="wind_direction"):
        odour.create_complaint(
            store, ACTOR, "OC9", "NORTH", "2026-03-04T00:00:00Z", wind_direction="upwards"
        )
    with pytest.raises(DomainError):
        odour.create_complaint(
            store, ACTOR, "OC9", "NORTH", "2026-03-04T00:00:00Z", source="aliens"
        )


def test_complaint_lifecycle_and_response_times(store: Store, seeded: None) -> None:
    with pytest.raises(DomainError):
        odour.transition_complaint(store, ACTOR, "OC1", "resolved", resolution="done")
    investigating = odour.transition_complaint(
        store, ACTOR, "OC1", "investigating", at="2026-03-02T06:00:00Z"
    )
    assert investigating["investigated_at"] == "2026-03-02T06:00:00Z"
    with pytest.raises(DomainError, match="resolution"):
        odour.transition_complaint(store, ACTOR, "OC1", "resolved", at="2026-03-03T06:00:00Z")
    resolved = odour.transition_complaint(
        store,
        ACTOR,
        "OC1",
        "resolved",
        at="2026-03-03T18:00:00Z",
        resolution="Cake pad covered; extraction fan repaired",
    )
    assert resolved["status"] == "resolved"
    with pytest.raises(DomainError, match="precede"):
        odour.transition_complaint(store, ACTOR, "OC2", "investigating", at="2026-03-01T00:00:00Z")
    summary = odour.odour_summary(store, "NORTH")
    # Investigation after 12h, resolution after 48h.
    assert summary["mean_investigation_hours"] == 12.0
    assert summary["mean_resolution_hours"] == 48.0


def test_odour_summary_hotspots(store: Store, seeded: None) -> None:
    summary = odour.odour_summary(store, "NORTH")
    assert summary["complaints"] == 3
    assert summary["open"] == 3
    assert summary["mean_intensity"] == 3.67
    assert summary["hotspot_source"] == "sludge_handling"
    by_source = {row["source"]: row for row in summary["by_source"]}
    assert by_source["sludge_handling"]["share_pct"] == 66.7
    assert by_source["sludge_handling"]["max_intensity"] == 5
    assert summary["by_wind_direction"][0] == {"wind_direction": "SW", "complaints": 2}
    assert summary["repeat_complainants"][0]["complainant"] == "Mrs Hart"
    assert summary["repeat_complainants"][0]["complaints"] == 2
    windowed = odour.odour_summary(store, "NORTH", "2026-03-02", "2026-03-02")
    assert windowed["complaints"] == 1
    empty = odour.odour_summary(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["hotspot_source"] is None


def test_odour_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    complaint = cli_ok(
        "odour",
        "add",
        "OC1",
        "--plant",
        "NORTH",
        "--received-at",
        "2026-03-01T18:00:00Z",
        "--source",
        "digester",
        "--intensity",
        "4",
        "--wind-direction",
        "NE",
    )
    assert complaint["status"] == "open"  # type: ignore[index]
    cli_ok("odour", "transition", "OC1", "investigating", "--at", "2026-03-02T06:00:00Z")
    code, summary = cli("odour", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["hotspot_source"] == "digester"  # type: ignore[index]
    cli_ok(
        "odour",
        "transition",
        "OC1",
        "resolved",
        "--at",
        "2026-03-03T06:00:00Z",
        "--resolution",
        "Pressure relief valve replaced",
    )
    cli_ok("odour", "summary", "--plant", "NORTH")
