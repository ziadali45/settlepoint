"""Standby generators: load tests, compliance, fuel autonomy."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import assets, generators
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "GEN1", "NORTH", "Standby set", "generator")
    assets.create_asset(store, ACTOR, "GEN2", "NORTH", "Old set", "generator")
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Pump", "pump")
    generators.record_test(
        store,
        ACTOR,
        "T1",
        "GEN1",
        "2026-03-01",
        60.0,
        60.0,
        fuel_litres=40.0,
        fuel_tank_litres=800.0,
        transferred=True,
    )
    generators.record_test(store, ACTOR, "T2", "GEN2", "2026-01-01", 50.0, 30.0, transferred=True)
    generators.record_test(store, ACTOR, "T3", "GEN2", "2026-03-05", 10.0, 15.0, transferred=True)


def test_record_test_validation(store: Store, seeded: None) -> None:
    assert generators.get_test(store, "T1")["successful"] is True
    assert generators.get_test(store, "T3")["successful"] is False  # light load
    failures = generators.list_tests(store, failures_only=True)
    assert [row["code"] for row in failures] == ["T3"]
    with pytest.raises(DomainError, match="not a generator"):
        generators.record_test(store, ACTOR, "T4", "PUMP1", "2026-03-06", 50.0, 30.0)
    with pytest.raises(DomainError, match="did not start"):
        generators.record_test(
            store, ACTOR, "T4", "GEN1", "2026-03-06", 50.0, 30.0, started_ok=False, transferred=True
        )
    with pytest.raises(DomainError, match="load_pct"):
        generators.record_test(store, ACTOR, "T4", "GEN1", "2026-03-06", 120.0, 30.0)


def test_generator_compliance(store: Store, seeded: None) -> None:
    result = generators.generator_compliance(store, "NORTH", "2026-03-20")
    by_code = {row["code"]: row for row in result["generators"]}
    gen1 = by_code["GEN1"]
    assert gen1["compliant"] is True
    assert gen1["days_since_successful_test"] == 19
    assert gen1["fuel_burn_litres_per_hour"] == 40.0
    assert gen1["fuel_autonomy_hours"] == 20.0
    gen2 = by_code["GEN2"]
    assert gen2["compliant"] is False
    assert gen2["days_since_successful_test"] == 78
    assert result["non_compliant"] == ["GEN2"]
    later = generators.generator_compliance(store, "NORTH", "2026-04-10")
    assert set(later["non_compliant"]) == {"GEN1", "GEN2"}


def test_generator_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("asset", "add", "GEN1", "--plant", "NORTH", "Standby set", "--kind", "generator")
    added = cli_ok(
        "asset",
        "generator-test",
        "T1",
        "--asset",
        "GEN1",
        "--tested-on",
        "2026-03-01",
        "--load-pct",
        "60",
        "--duration-min",
        "60",
        "--fuel-litres",
        "40",
        "--fuel-tank-litres",
        "800",
        "--transferred",
    )
    assert added["successful"] is True  # type: ignore[index]
    compliance = cli_ok(
        "asset", "generator-compliance", "--plant", "NORTH", "--as-of", "2026-03-20"
    )
    assert compliance["non_compliant"] == []  # type: ignore[index]
    failed_code, _ = cli(
        "asset",
        "generator-test",
        "T2",
        "--asset",
        "GEN1",
        "--tested-on",
        "2026-03-21",
        "--load-pct",
        "0",
        "--duration-min",
        "5",
        "--failed-to-start",
    )
    assert failed_code == 1
