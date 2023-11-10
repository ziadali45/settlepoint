"""Chemical deliveries: specification acceptance and stock receipt."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import chemicals, deliveries
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric sulphate", "L")
    deliveries.record_delivery(
        store, ACTOR, "D1", "NORTH", "FERRIC", "ChemCo", "2026-03-01", 5000.0, 41.0, 40.0, 42.0
    )
    deliveries.record_delivery(
        store, ACTOR, "D2", "NORTH", "FERRIC", "ChemCo", "2026-03-08", 5000.0, 38.0, 40.0, 42.0
    )
    deliveries.record_delivery(
        store, ACTOR, "D3", "NORTH", "FERRIC", "BulkChem", "2026-03-10", 4000.0, 40.5, 40.0, 42.0
    )


def test_acceptance_and_stock(store: Store, seeded: None) -> None:
    assert deliveries.get_delivery(store, "D1")["accepted"] == 1
    assert deliveries.get_delivery(store, "D2")["accepted"] == 0
    level = chemicals.stock_level(store, "NORTH", "FERRIC")
    assert level["quantity"] == 9000.0  # rejected load never reached stock
    rejected = deliveries.list_deliveries(store, "FERRIC", rejected_only=True)
    assert [row["code"] for row in rejected] == ["D2"]
    with pytest.raises(DomainError, match="spec_max_pct"):
        deliveries.record_delivery(
            store, ACTOR, "D4", "NORTH", "FERRIC", "ChemCo", "2026-03-11", 100.0, 41.0, 42.0, 40.0
        )
    with pytest.raises(DomainError):
        deliveries.record_delivery(
            store, ACTOR, "D1", "NORTH", "FERRIC", "ChemCo", "2026-03-11", 100.0, 41.0, 40.0, 42.0
        )


def test_delivery_summary(store: Store, seeded: None) -> None:
    summary = deliveries.delivery_summary(store, "FERRIC")
    assert summary["deliveries"] == 3
    assert summary["rejected"] == 1
    assert summary["rejection_rate_pct"] == 33.3
    by_supplier = {row["supplier"]: row for row in summary["by_supplier"]}
    assert by_supplier["ChemCo"]["rejection_rate_pct"] == 50.0
    assert by_supplier["ChemCo"]["accepted_quantity"] == 5000.0
    assert by_supplier["BulkChem"]["mean_deviation_from_spec_midpoint_pct"] == -0.5
    assert deliveries.delivery_summary(store, "FERRIC", "2027-01-01")["partial"] is True


def test_delivery_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("chemical", "add", "FERRIC", "Ferric sulphate", "--unit", "L")
    accepted = cli_ok(
        "chemical",
        "delivery-record",
        "D1",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--supplier",
        "ChemCo",
        "--on-date",
        "2026-03-01",
        "--quantity",
        "5000",
        "--concentration-pct",
        "41",
        "--spec-min-pct",
        "40",
        "--spec-max-pct",
        "42",
    )
    assert accepted["accepted"] == 1  # type: ignore[index]
    summary = cli_ok("chemical", "delivery-summary", "--chemical", "FERRIC")
    assert summary["rejected"] == 0  # type: ignore[index]
    rows = cli_ok("chemical", "deliveries", "--chemical", "FERRIC")
    assert len(rows) == 1  # type: ignore[arg-type]
