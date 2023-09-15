"""Landbank: nutrient ceilings, rolling loading, headroom."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import landbank, sludge
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    landbank.create_field(store, ACTOR, "F1", "Home Farm", 10.0)
    landbank.create_field(store, ACTOR, "F2", "River Field", 20.0)
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-02-01", 40.0, 25.0)
    sludge.create_sludge_batch(store, ACTOR, "SB2", "NORTH", "2026-02-15", 200.0, 25.0)


def test_field_register(store: Store, seeded: None) -> None:
    assert [f["code"] for f in landbank.list_fields(store)] == ["F1", "F2"]
    field = landbank.get_field(store, "F1")
    assert field["nitrogen_limit_kg_ha"] == 250.0
    with pytest.raises(DomainError):
        landbank.create_field(store, ACTOR, "F1", "Duplicate", 5.0)
    with pytest.raises(DomainError):
        landbank.create_field(store, ACTOR, "F3", "No area", 0.0)
    landbank.set_field_status(store, ACTOR, "F2", "resting")
    assert [f["code"] for f in landbank.list_fields(store, "available")] == ["F1"]
    with pytest.raises(DomainError, match="not available"):
        landbank.apply_to_field(store, ACTOR, "A1", "F2", "SB1", "2026-03-01")


def test_application_loading_and_ceiling(store: Store, seeded: None) -> None:
    # SB1 is 10 dry tonnes; at 4% N that is 400 kg over 10 ha = 40 kg/ha.
    application = landbank.apply_to_field(store, ACTOR, "A1", "F1", "SB1", "2026-03-01")
    assert application["dry_tonnes"] == 10.0
    summary = landbank.landbank_summary(store, "2026-03-02")
    fields = {f["code"]: f for f in summary["fields"]}
    assert fields["F1"]["nitrogen_kg_ha"] == 40.0
    assert fields["F1"]["phosphorus_kg_ha"] == 20.0
    assert fields["F1"]["nitrogen_headroom_kg_ha"] == 210.0
    assert fields["F1"]["near_ceiling"] is False
    # SB2 is 50 dry tonnes: +200 kg/ha N would reach 240, still legal;
    # a second identical load would breach and must be refused.
    landbank.apply_to_field(store, ACTOR, "A2", "F1", "SB2", "2026-03-05", phosphorus_pct=1.0)
    with pytest.raises(DomainError, match="nitrogen"):
        landbank.apply_to_field(store, ACTOR, "A3", "F1", "SB2", "2026-03-06", phosphorus_pct=1.0)
    summary = landbank.landbank_summary(store, "2026-03-07")
    fields = {f["code"]: f for f in summary["fields"]}
    assert fields["F1"]["nitrogen_kg_ha"] == 240.0
    assert fields["F1"]["near_ceiling"] is True
    assert summary["near_ceiling_fields"] == ["F1"]


def test_rolling_window_expires_old_applications(store: Store, seeded: None) -> None:
    landbank.apply_to_field(store, ACTOR, "A1", "F1", "SB2", "2025-03-01", phosphorus_pct=1.0)
    # Thirteen months later the old load no longer counts.
    summary = landbank.landbank_summary(store, "2026-04-02")
    fields = {f["code"]: f for f in summary["fields"]}
    assert fields["F1"]["applications_12m"] == 0
    assert fields["F1"]["nitrogen_kg_ha"] == 0.0
    landbank.apply_to_field(store, ACTOR, "A2", "F1", "SB2", "2026-04-02", phosphorus_pct=1.0)
    assert len(landbank.list_applications(store, "F1")) == 2


def test_phosphorus_ceiling_and_validation(store: Store, seeded: None) -> None:
    with pytest.raises(DomainError, match="phosphorus"):
        landbank.apply_to_field(
            store,
            ACTOR,
            "A1",
            "F1",
            "SB1",
            "2026-03-01",
            dry_tonnes=50.0,
            nitrogen_pct=1.0,
            phosphorus_pct=2.0,
        )
    with pytest.raises(DomainError, match="nitrogen_pct"):
        landbank.apply_to_field(store, ACTOR, "A1", "F1", "SB1", "2026-03-01", nitrogen_pct=101.0)
    with pytest.raises(DomainError):
        landbank.apply_to_field(store, ACTOR, "A1", "F1", "NOPE", "2026-03-01")


def test_landbank_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("landbank", "field-add", "F1", "Home Farm", "--area-ha", "10")
    cli_ok(
        "sludge",
        "add",
        "SB1",
        "--plant",
        "NORTH",
        "--produced-on",
        "2026-02-01",
        "--wet-tonnes",
        "40",
        "--dry-solids-pct",
        "25",
    )
    application = cli_ok(
        "landbank", "apply", "A1", "--field", "F1", "--batch", "SB1", "--on-date", "2026-03-01"
    )
    assert application["dry_tonnes"] == 10.0  # type: ignore[index]
    summary = cli_ok("landbank", "summary", "--as-of", "2026-03-02")
    assert summary["available_area_ha"] == 10.0  # type: ignore[index]
    fields = cli_ok("landbank", "fields")
    assert len(fields) == 1  # type: ignore[arg-type]
