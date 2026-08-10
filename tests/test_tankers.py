"""Tanker scheduling: capacity, windows, lifecycle and reporting."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import chemicals, sludge, tanker_jobs, tankers
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def fleet(store: Store, plant: dict[str, object]) -> None:
    tankers.create_tanker(store, ACTOR, "TK1", "Big tanker", 30.0, home_plant_code="NORTH")
    tankers.create_tanker(store, ACTOR, "TK2", "Small tanker", 12.0, compartment_count=2)
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric chloride", "kg")


def test_tanker_register_validation(store: Store, fleet: None) -> None:
    assert [t["code"] for t in tankers.list_tankers(store)] == ["TK1", "TK2"]
    assert tankers.list_tankers(store, "maintenance") == []
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK1", "Duplicate", 10.0)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK3", "No capacity", 0.0)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK3", "Too many pots", 10.0, compartment_count=9)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, None, "TK3", "No actor", 10.0)
    with pytest.raises(DomainError):
        tankers.get_tanker(store, "NOPE")


def test_schedule_sludge_and_chemical_jobs(store: Store, fleet: None) -> None:
    job = tanker_jobs.schedule_job(
        store,
        ACTOR,
        "J1",
        "TK1",
        "NORTH",
        "sludge_out",
        "2026-03-05",
        20.0,
        window_start="06:00",
        window_end="10:00",
        sludge_batch_code="SB1",
        destination="Land bank A",
    )
    assert job["status"] == "planned"
    assert job["sludge_batch_code"] == "SB1"
    delivery = tanker_jobs.schedule_job(
        store,
        ACTOR,
        "J2",
        "TK1",
        "NORTH",
        "chemical_in",
        "2026-03-05",
        10.0,
        window_start="10:00",
        window_end="12:00",
        chemical_code="FECL3",
    )
    assert delivery["chemical_code"] == "FECL3"
    assert [j["code"] for j in tanker_jobs.list_jobs(store, on_date="2026-03-05")] == ["J1", "J2"]
    assert len(tanker_jobs.list_jobs(store, plant_code="NORTH", status="planned")) == 2


def test_schedule_rejects_over_capacity_and_overlap(store: Store, fleet: None) -> None:
    tanker_jobs.schedule_job(
        store,
        ACTOR,
        "J1",
        "TK2",
        "NORTH",
        "liquor_transfer",
        "2026-03-05",
        9.0,
        window_start="06:00",
        window_end="09:00",
    )
    with pytest.raises(DomainError, match="does not fit"):
        tanker_jobs.schedule_job(
            store,
            ACTOR,
            "J2",
            "TK2",
            "NORTH",
            "washwater",
            "2026-03-05",
            4.0,
            window_start="09:00",
            window_end="10:00",
        )
    with pytest.raises(DomainError, match="overlaps job J1"):
        tanker_jobs.schedule_job(
            store,
            ACTOR,
            "J3",
            "TK2",
            "NORTH",
            "washwater",
            "2026-03-05",
            2.0,
            window_start="08:30",
            window_end="09:30",
        )
    # The same load fits the next day.
    tanker_jobs.schedule_job(store, ACTOR, "J4", "TK2", "NORTH", "washwater", "2026-03-06", 4.0)
    assert tanker_jobs.get_job(store, "J4")["volume_m3"] == 4.0


def test_schedule_requires_kind_reference(store: Store, fleet: None) -> None:
    with pytest.raises(DomainError, match="must name its batch"):
        tanker_jobs.schedule_job(
            store, ACTOR, "J1", "TK1", "NORTH", "sludge_out", "2026-03-05", 5.0
        )
    with pytest.raises(DomainError, match="must name its chemical"):
        tanker_jobs.schedule_job(
            store, ACTOR, "J1", "TK1", "NORTH", "chemical_in", "2026-03-05", 5.0
        )
    with pytest.raises(DomainError):
        tanker_jobs.schedule_job(
            store,
            ACTOR,
            "J1",
            "TK1",
            "NORTH",
            "sludge_out",
            "2026-03-05",
            5.0,
            sludge_batch_code="NOPE",
        )
    with pytest.raises(DomainError, match="window_end"):
        tanker_jobs.schedule_job(
            store,
            ACTOR,
            "J1",
            "TK1",
            "NORTH",
            "washwater",
            "2026-03-05",
            5.0,
            window_start="10:00",
            window_end="09:00",
        )
    with pytest.raises(DomainError, match="HH:MM"):
        tanker_jobs.schedule_job(
            store, ACTOR, "J1", "TK1", "NORTH", "washwater", "2026-03-05", 5.0, window_start="8am"
        )


def _book(store: Store, code: str, day: str, volume: float) -> None:
    tanker_jobs.schedule_job(
        store, ACTOR, code, "TK1", "NORTH", "sludge_out", day, volume, sludge_batch_code="SB1"
    )


def test_job_lifecycle_and_completion_volume(store: Store, fleet: None) -> None:
    _book(store, "J1", "2026-03-05", 20.0)
    with pytest.raises(DomainError):
        tanker_jobs.transition_job(store, ACTOR, "J1", "completed", actual_volume_m3=19.0)
    tanker_jobs.transition_job(store, ACTOR, "J1", "confirmed")
    tanker_jobs.transition_job(store, ACTOR, "J1", "in_progress")
    with pytest.raises(DomainError, match="must record"):
        tanker_jobs.transition_job(store, ACTOR, "J1", "completed")
    with pytest.raises(DomainError, match="capacity"):
        tanker_jobs.transition_job(store, ACTOR, "J1", "completed", actual_volume_m3=31.0)
    done = tanker_jobs.transition_job(
        store, ACTOR, "J1", "completed", actual_volume_m3=19.5, completed_on="2026-03-06"
    )
    assert done["actual_volume_m3"] == 19.5
    assert done["completed_on"] == "2026-03-06"
    with pytest.raises(DomainError):
        tanker_jobs.transition_job(store, ACTOR, "J1", "planned")


def test_tanker_status_blocked_by_open_jobs(store: Store, fleet: None) -> None:
    _book(store, "J1", "2026-03-05", 10.0)
    with pytest.raises(DomainError, match="open jobs"):
        tankers.set_tanker_status(store, ACTOR, "TK1", "maintenance")
    tanker_jobs.transition_job(store, ACTOR, "J1", "cancelled")
    assert tankers.set_tanker_status(store, ACTOR, "TK1", "maintenance")["status"] == "maintenance"
    with pytest.raises(DomainError, match="not available"):
        _book(store, "J2", "2026-03-07", 5.0)
    tankers.set_tanker_status(store, ACTOR, "TK1", "available")
    _book(store, "J2", "2026-03-07", 5.0)


def test_day_plan_headroom_and_utilisation(store: Store, fleet: None) -> None:
    tanker_jobs.schedule_job(
        store,
        ACTOR,
        "J1",
        "TK1",
        "NORTH",
        "sludge_out",
        "2026-03-05",
        20.0,
        window_start="06:00",
        window_end="10:00",
        sludge_batch_code="SB1",
    )
    tanker_jobs.schedule_job(
        store,
        ACTOR,
        "J2",
        "TK2",
        "NORTH",
        "washwater",
        "2026-03-05",
        6.0,
        window_start="06:00",
        window_end="08:00",
    )
    plan = tanker_jobs.day_plan(store, "2026-03-05")
    by_code = {t["tanker_code"]: t for t in plan["tankers"]}
    assert by_code["TK1"]["booked_m3"] == 20.0
    assert by_code["TK1"]["headroom_m3"] == 10.0
    assert by_code["TK1"]["utilisation_pct"] == 66.7
    assert [j["code"] for j in by_code["TK1"]["jobs_detail"]] == ["J1"]
    assert by_code["TK2"]["utilisation_pct"] == 50.0
    assert plan["total_booked_m3"] == 26.0
    assert plan["total_capacity_m3"] == 42.0
    assert plan["partial"] is False
    empty = tanker_jobs.day_plan(store, "2026-03-09")
    assert empty["total_booked_m3"] == 0.0


def test_summary_overdue_and_completion_rate(store: Store, fleet: None) -> None:
    _book(store, "J1", "2026-03-01", 10.0)
    _book(store, "J2", "2026-03-02", 10.0)
    _book(store, "J3", "2026-03-20", 10.0)
    tanker_jobs.transition_job(store, ACTOR, "J1", "confirmed")
    tanker_jobs.transition_job(store, ACTOR, "J1", "in_progress")
    tanker_jobs.transition_job(store, ACTOR, "J1", "completed", actual_volume_m3=9.0)
    tanker_jobs.transition_job(store, ACTOR, "J3", "cancelled")
    summary = tankers.tanker_summary(store, as_of="2026-03-10")
    assert summary["jobs"] == 3
    assert summary["completed"] == 1
    assert summary["cancelled"] == 1
    assert summary["completion_rate_pct"] == 50.0
    assert summary["overdue"] == 1
    assert [j["code"] for j in summary["overdue_jobs"]] == ["J2"]
    kinds = {row["kind"]: row for row in summary["by_kind"]}
    assert kinds["sludge_out"]["planned_m3"] == 20.0
    assert kinds["sludge_out"]["moved_m3"] == 9.0


def test_tanker_cli_round_trip(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("tanker", "add", "TK1", "Big tanker", "--capacity-m3", "30", "--plant", "NORTH")
    cli_ok("chemical", "add", "FECL3", "Ferric chloride", "--unit", "kg")
    job = cli_ok(
        "tanker",
        "schedule",
        "J1",
        "--tanker",
        "TK1",
        "--plant",
        "NORTH",
        "--kind",
        "chemical_in",
        "--on-date",
        "2026-03-05",
        "--volume-m3",
        "10",
        "--chemical",
        "FECL3",
    )
    assert job["status"] == "planned"  # type: ignore[index]
    plan = cli_ok("tanker", "day-plan", "--on-date", "2026-03-05")
    assert plan["total_booked_m3"] == 10.0  # type: ignore[index]
    code, summary = cli("tanker", "summary", "--as-of", "2026-03-10")
    assert code == 1
    assert summary["overdue"] == 1  # type: ignore[index]
