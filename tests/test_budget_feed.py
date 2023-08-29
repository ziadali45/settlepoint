"""Ledger-derived budget actuals: derivation, reconciliation, posting."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import budget_feed, budgets, chemicals, costing, energy, maintenance, sludge, specs
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner

PERIOD = specs.now_utc().strftime("%Y-%m")


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Incomer", "electricity", 12500)
    energy.record_reading(store, ACTOR, "ELEC1", f"{PERIOD}-05", 10000.0)  # $1,250.00
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric chloride", "kg", unit_cost_cents=80)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 1000.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 250.0)  # 250 x 80c
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Fix blower")
    costing.add_labour(store, ACTOR, "WO1", f"{PERIOD}-06", 4.0, 5000)  # 20,000c
    costing.add_part(store, ACTOR, "WO1", "Bearing", 2.0, 15000)  # 30,000c
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", f"{PERIOD}-01", 40.0, 25.0)
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "digesting")
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "digested")
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "dewatered")
    sludge.transition_sludge_batch(
        store,
        ACTOR,
        "SB1",
        "disposed",
        disposal_route="land_application",
        disposed_on=f"{PERIOD}-07",
        cost_cents=45000,
    )


def _by_category(result: dict[str, object]) -> dict[str, dict[str, object]]:
    return {row["category"]: row for row in result["categories"]}  # type: ignore[attr-defined]


def test_derived_actuals_from_ledgers(store: Store, seeded: None) -> None:
    derived = budget_feed.derived_actuals(store, "NORTH", PERIOD)
    categories = _by_category(derived)
    assert categories["energy"]["derived_cents"] == 125000
    assert categories["chemicals"]["derived_cents"] == 20000
    assert categories["labour"]["derived_cents"] == 20000
    assert categories["maintenance"]["derived_cents"] == 30000
    assert categories["sludge_disposal"]["derived_cents"] == 45000
    assert derived["total_derived_cents"] == 240000
    assert derived["partial"] is False
    empty = budget_feed.derived_actuals(store, "NORTH", "2020-01")
    assert empty["total_derived_cents"] == 0
    assert empty["partial"] is True
    with pytest.raises(DomainError):
        budget_feed.derived_actuals(store, "NORTH", "2026-13")


def test_reconcile_against_manual_entries(store: Store, seeded: None) -> None:
    budgets.record_actual(store, ACTOR, "MAN1", "NORTH", "energy", f"{PERIOD}-10", 100000)
    reconciliation = budget_feed.reconcile_actuals(store, "NORTH", PERIOD)
    categories = _by_category(reconciliation)
    assert categories["energy"]["manual_cents"] == 100000
    assert categories["energy"]["auto_posted_cents"] == 0
    assert categories["energy"]["unrecorded_cents"] == 125000
    assert reconciliation["total_unrecorded_cents"] == 240000


def test_post_derived_is_idempotent_and_tracks_changes(store: Store, seeded: None) -> None:
    first = budget_feed.post_derived_actuals(store, ACTOR, "NORTH", PERIOD)
    assert first["posted_count"] == 5
    assert first["posted_cents"] == 240000
    assert first["reconciliation"]["total_unrecorded_cents"] == 0
    second = budget_feed.post_derived_actuals(store, ACTOR, "NORTH", PERIOD)
    assert second["posted_count"] == 0
    # More energy lands in the ledgers; only the difference posts.
    energy.record_reading(store, ACTOR, "ELEC1", f"{PERIOD}-08", 2000.0)  # $250.00
    third = budget_feed.post_derived_actuals(store, ACTOR, "NORTH", PERIOD)
    assert third["posted_count"] == 1
    assert third["posted_cents"] == 25000
    assert third["posted"][0]["code"].endswith("-2")
    variance = budgets.variance_report(store, "NORTH", PERIOD)
    assert variance["total_spent_cents"] == 265000
    with pytest.raises(DomainError):
        budget_feed.post_derived_actuals(store, None, "NORTH", PERIOD)


def test_budget_feed_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "energy",
        "meter-add",
        "ELEC1",
        "--plant",
        "NORTH",
        "Incomer",
        "--kind",
        "electricity",
        "--tariff",
        "0.125",
    )
    cli_ok("energy", "record", "--meter", "ELEC1", f"{PERIOD}-05", "10000")
    derived = cli_ok("budget", "derived", "--plant", "NORTH", "--period", PERIOD)
    assert derived["total_derived_cents"] == 125000  # type: ignore[index]
    code, reconciliation = cli("budget", "reconcile", "--plant", "NORTH", "--period", PERIOD)
    assert code == 1
    assert reconciliation["total_unrecorded_cents"] == 125000  # type: ignore[index]
    posted = cli_ok("budget", "post-derived", "--plant", "NORTH", "--period", PERIOD)
    assert posted["posted_count"] == 1  # type: ignore[index]
    cli_ok("budget", "reconcile", "--plant", "NORTH", "--period", PERIOD)
