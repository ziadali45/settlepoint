"""UV disinfection: dose compliance and failure causes."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import uv
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    uv.record_reading(
        store, ACTOR, "NORTH", "2026-03-01", 20000.0, 65.0, 35.0, 12, 12, lamp_power_kw=30.0
    )
    uv.record_reading(
        store, ACTOR, "NORTH", "2026-03-02", 22000.0, 60.0, 32.0, 12, 12, lamp_power_kw=30.0
    )
    uv.record_reading(
        store, ACTOR, "NORTH", "2026-03-03", 30000.0, 50.0, 22.0, 10, 12, lamp_power_kw=25.0
    )
    uv.record_reading(
        store, ACTOR, "NORTH", "2026-03-04", 20000.0, 62.0, 28.0, 12, 12, lamp_power_kw=30.0
    )


def test_record_validation(store: Store, seeded: None) -> None:
    assert len(uv.list_readings(store, "NORTH")) == 4
    with pytest.raises(DomainError):
        uv.record_reading(store, ACTOR, "NORTH", "2026-03-01", 1.0, 60.0, 30.0, 1, 1)
    with pytest.raises(DomainError, match="uvt_pct"):
        uv.record_reading(store, ACTOR, "NORTH", "2026-03-05", 1.0, 0.0, 30.0, 1, 1)
    with pytest.raises(DomainError, match="lamps_on"):
        uv.record_reading(store, ACTOR, "NORTH", "2026-03-05", 1.0, 60.0, 30.0, 13, 12)
    with pytest.raises(DomainError):
        uv.record_reading(store, ACTOR, "NOPE", "2026-03-05", 1.0, 60.0, 30.0, 1, 1)


def test_uv_summary(store: Store, seeded: None) -> None:
    summary = uv.uv_summary(store, "NORTH")
    assert summary["readings"] == 4
    assert summary["compliant_days"] == 2
    assert summary["compliance_pct"] == 50.0
    assert summary["min_dose_mj_cm2"] == 22.0
    assert summary["mean_uvt_pct"] == 59.2
    failing = {day["read_on"]: day for day in summary["failing_days"]}
    assert set(failing) == {"2026-03-03", "2026-03-04"}
    assert failing["2026-03-03"]["causes"] == ["dose_below_target", "low_uvt", "lamps_out"]
    assert failing["2026-03-03"]["lamp_availability_pct"] == 83.3
    assert failing["2026-03-04"]["causes"] == ["dose_below_target"]
    assert summary["partial"] is False
    relaxed = uv.uv_summary(store, "NORTH", target_dose_mj_cm2=20.0, min_uvt_pct=45.0)
    assert relaxed["compliance_pct"] == 100.0
    assert uv.uv_summary(store, "NORTH", "2027-01-01")["partial"] is True


def test_uv_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "uv",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--flow-m3d",
        "20000",
        "--uvt-pct",
        "65",
        "--dose-mj-cm2",
        "35",
        "--lamps-on",
        "12",
        "--lamps-total",
        "12",
    )
    summary = cli_ok("uv", "summary", "--plant", "NORTH")
    assert summary["compliance_pct"] == 100.0  # type: ignore[index]
    readings = cli_ok("uv", "readings", "--plant", "NORTH")
    assert len(readings) == 1  # type: ignore[arg-type]
