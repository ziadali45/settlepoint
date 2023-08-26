"""Rehabilitation prioritisation: scoring, ranking, programme."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import network, network_assets, network_events, network_overflows, rehab
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    for code, cover, invert in (
        ("MH1", 52.4, 49.2),
        ("MH2", 51.8, 48.4),
        ("MH3", 51.0, 47.9),
        ("MH4", 50.5, 47.5),
    ):
        network_assets.create_manhole(store, ACTOR, code, "NE", cover - invert, cover, invert)
    # Old, large, clay, worst grade: should rank first.
    network_assets.create_pipe(
        store, ACTOR, "POLD", "MH1", "MH2", 600, 100.0, "clay", installed_on="1960-01-01"
    )
    network_events.create_inspection(
        store, ACTOR, "I1", "POLD", "2025-06-01", "cctv", 5, "sam", defects="collapsed crown"
    )
    # New plastic pipe in good condition.
    network_assets.create_pipe(
        store, ACTOR, "PNEW", "MH2", "MH3", 225, 80.0, "hdpe", installed_on="2020-01-01"
    )
    network_events.create_inspection(store, ACTOR, "I2", "PNEW", "2025-06-01", "cctv", 1, "sam")
    # Uninspected pipe: flagged, not assumed sound.
    network_assets.create_pipe(store, ACTOR, "PUNK", "MH3", "MH4", 300, 50.0, "concrete")
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV1",
        "NE",
        "2026-01-15T10:00:00Z",
        "blockage",
        estimated_volume_m3=120.0,
        ended_at="2026-01-15T12:00:00Z",
    )


def test_ranking_scores_and_bands(store: Store, seeded: None) -> None:
    ranking = rehab.rehab_ranking(store, as_of="2026-03-01")
    pipes = {row["pipe_code"]: row for row in ranking["pipes"]}
    assert ranking["pipes"][0]["pipe_code"] == "POLD"
    old = pipes["POLD"]
    assert old["components"]["condition"] == 45.0
    assert old["components"]["age"] == 9.9  # 66 years of 100, weighted 15
    assert old["components"]["material"] == 13.5
    assert old["components"]["diameter"] == 4.0
    # One closed overflow in the catchment: 1/10 of 15 points.
    assert old["components"]["overflows"] == 1.5
    assert old["score"] == 73.9
    assert old["band"] == "critical"
    assert old["estimated_cost_cents"] == 100 * 120_000
    new = pipes["PNEW"]
    assert new["score"] < 20
    assert new["band"] == "low"
    assert ranking["unassessed"] == ["PUNK"]
    assert pipes["PUNK"]["assessed"] is False
    assert ranking["partial"] is True
    assert ranking["by_band"]["critical"] == 1


def test_ranking_filters(store: Store, seeded: None) -> None:
    only_high = rehab.rehab_ranking(store, as_of="2026-03-01", min_score=50.0)
    assert [row["pipe_code"] for row in only_high["pipes"]] == ["POLD"]
    limited = rehab.rehab_ranking(store, as_of="2026-03-01", limit=1)
    assert len(limited["pipes"]) == 1
    assert limited["total_pipes"] == 3
    empty = rehab.rehab_ranking(store, catchment_code="NOPE", as_of="2026-03-01")
    assert empty["total_pipes"] == 0
    assert empty["partial"] is True
    with pytest.raises(DomainError):
        rehab.rehab_ranking(store, min_score=101.0)
    with pytest.raises(DomainError):
        rehab.rehab_ranking(store, limit=0)


def test_programme_budget_and_deferrals(store: Store, seeded: None) -> None:
    # POLD costs 12,000,000 cents; PNEW 80m x 45,000 = 3,600,000;
    # PUNK 50m x 70,000 = 3,500,000. Budget fits POLD + PUNK only if
    # PNEW is skipped by price, but greedy order takes PNEW second
    # when it fits, so use a budget that forces a deferral.
    programme = rehab.rehab_programme(store, 15_500_000, as_of="2026-03-01")
    assert [row["pipe_code"] for row in programme["selected"]] == ["POLD", "PUNK"]
    assert [row["pipe_code"] for row in programme["deferred"]] == ["PNEW"]
    assert programme["spent_cents"] == 15_500_000
    assert programme["remaining_cents"] == 0
    assert programme["selected_length_m"] == 150.0
    generous = rehab.rehab_programme(store, 100_000_000, as_of="2026-03-01")
    assert generous["selected_count"] == 3
    assert generous["deferred_count"] == 0
    with pytest.raises(DomainError):
        rehab.rehab_programme(store, -1)


def test_rehab_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("catchment", "add", "NE", "--plant", "NORTH", "North East", "--area-ha", "125.5")
    cli_ok(
        "manhole",
        "add",
        "MH1",
        "--catchment",
        "NE",
        "--depth-m",
        "3.2",
        "--cover-level-m",
        "52.4",
        "--invert-level-m",
        "49.2",
    )
    cli_ok(
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "NE",
        "--depth-m",
        "3.4",
        "--cover-level-m",
        "51.8",
        "--invert-level-m",
        "48.4",
    )
    cli_ok(
        "pipe",
        "add",
        "P1",
        "--upstream",
        "MH1",
        "--downstream",
        "MH2",
        "--diameter-mm",
        "300",
        "--length-m",
        "80",
        "--material",
        "clay",
    )
    code, ranking = cli("pipe", "rehab-ranking", "--as-of", "2026-03-01")
    assert code == 1  # uninspected pipe makes the answer partial
    assert ranking["unassessed"] == ["P1"]  # type: ignore[index]
    code, programme = cli("pipe", "rehab-programme", "--budget", "100000", "--as-of", "2026-03-01")
    assert code == 1  # partial: the only pipe is uninspected
    assert programme["selected_count"] == 1  # type: ignore[index]
