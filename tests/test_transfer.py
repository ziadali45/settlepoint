"""Export/import round-trip, partial import, backup and restore."""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

from settlepoint import (
    billing,
    certifications,
    chemicals,
    compliance,
    compliance_samples,
    dosing,
    energy,
    energy_tariffs,
    manifests,
    network,
    network_assets,
    network_events,
    network_overflows,
    people,
    permissions,
    plants,
    renewals,
    sampling,
    sludge,
    trade,
    trade_discharges,
    transfer,
    transfer_backup,
    transfer_import,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric", "kg")
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 100.0)
    billing.create_customer(store, ACTOR, "ACME", "Acme")
    billing.create_invoice(
        store, ACTOR, "INV1", "ACME", "2026-03-01", "2026-03-31", [("Usage", 2.0, 150)]
    )


def test_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        _seed(source)
        bundle = transfer.export_bundle(source)
    assert bundle["format"] == "settlepoint-export"
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["failure_count"] == 0
        assert plants.get_plant(target, "NORTH")["name"] == "North Works"
        assert billing.get_invoice(target, "INV1")["total_cents"] == 300
        assert chemicals.stock_level(target, "NORTH", "FECL3")["quantity"] == 100.0


def test_import_partial_reports_bad_rows(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        _seed(source)
        bundle = transfer.export_bundle(source)
    bundle["data"]["plants"].append(
        {
            "code": "NORTH",
            "name": "Dupe",
            "design_flow_m3d": 1.0,
            "status": "active",
            "created_at": "2026-01-01T00:00:00Z",
        }
    )
    bundle["data"]["customers"].append({"code": "BAD", "surprise": True})
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is True
        assert result["failure_count"] == 2
        # Good rows still landed.
        assert plants.get_plant(target, "NORTH")["name"] == "North Works"


def test_import_rejects_wrong_format_and_unknown_tables(tmp_path: Path) -> None:
    with Store(tmp_path / "b.db") as target:
        with pytest.raises(DomainError):
            transfer_import.import_bundle(target, ACTOR, {"format": "other"})
        with pytest.raises(DomainError):
            transfer_import.import_bundle(
                target,
                ACTOR,
                {"format": "settlepoint-export", "format_version": 1, "data": {"secrets": []}},
            )
        with pytest.raises(DomainError):
            transfer_import.import_bundle(
                target, None, {"format": "settlepoint-export", "format_version": 1, "data": {}}
            )


def test_import_validates_bundle_against_export_schema(tmp_path: Path) -> None:
    base = {"format": "settlepoint-export", "format_version": 1, "data": {}}
    with Store(tmp_path / "b.db") as target:
        assert transfer_import.import_bundle(target, ACTOR, dict(base))["imported_rows"] == 0
        invalid_bundles = [
            {**base, "format_version": "1"},
            {**base, "app_version": 3},
            {**base, "surprise": True},
            {**base, "data": {"plants": {"code": "NORTH"}}},
            {**base, "data": {"plants": ["NORTH"]}},
            {**base, "data": {"plants": [{"code": {"nested": True}}]}},
            {"format": "settlepoint-export", "format_version": 1},
        ]
        for bundle in invalid_bundles:
            with pytest.raises(DomainError) as excinfo:
                transfer_import.import_bundle(target, ACTOR, bundle)
            assert excinfo.value.code == "invalid_input"
        # The explicit version refusal still fires before schema checks.
        with pytest.raises(DomainError, match="unsupported"):
            transfer_import.import_bundle(target, ACTOR, {**base, "format_version": 2})


def test_write_and_read_export_file(tmp_path: Path) -> None:
    path = tmp_path / "bundle.json"
    with Store(tmp_path / "a.db") as source:
        _seed(source)
        written = transfer.write_export(source, path)
    assert written["total_rows"] >= 5
    assert stat.S_IMODE(path.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)
    assert json.loads(path.read_text())["format"] == "settlepoint-export"
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.read_import(target, ACTOR, path)
        assert result["partial"] is False


def test_backup_and_restore(tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    with Store(tmp_path / "a.db") as source:
        _seed(source)
        result = transfer_backup.backup_database(source, backup)
    assert result["integrity"] == "ok"
    assert stat.S_IMODE(backup.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)
    outcome = transfer_backup.restore_database(backup, restored)
    assert outcome["counts"]["plants"] == 1
    with Store(restored) as store:
        assert plants.get_plant(store, "NORTH")["design_flow_m3d"] == 42000.0


def test_network_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        network.create_catchment(source, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)
        network_assets.create_manhole(source, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
        network_assets.create_manhole(source, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
        network_assets.create_pipe(source, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
        network_events.create_inspection(source, ACTOR, "I1", "P1", "2026-01-01", "cctv", 3, "sam")
        network_overflows.create_overflow(
            source,
            ACTOR,
            "CSO1",
            "NE",
            "2026-03-01T02:00:00Z",
            "blockage",
            estimated_volume_m3=25.0,
            ended_at="2026-03-01T04:00:00Z",
        )
        bundle = transfer.export_bundle(source)
    assert bundle["data"]["catchments"][0]["code"] == "NE"
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["pipe_segments"] == 1
        assert result["imported"]["overflow_events"] == 1
        pipe = network_assets.get_pipe(target, "P1")
        assert pipe["gradient_pct"] == 1.0
        assert pipe["latest_condition_grade"] == 3
        assert network_overflows.get_overflow(target, "CSO1")["duration_hours"] == 2.0


def test_sludge_energy_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        sludge.create_sludge_batch(source, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
        sludge.transition_sludge_batch(
            source,
            ACTOR,
            "SB1",
            "disposed",
            disposal_route="landfill",
            disposed_on="2026-03-10",
            cost_cents=30000,
        )
        energy.create_meter(source, ACTOR, "ELEC1", "NORTH", "Main", "electricity", 12500)
        energy.record_reading(source, ACTOR, "ELEC1", "2026-03-01", 12000.0)
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["sludge_batches"] == 1
        assert result["imported"]["energy_readings"] == 1
        assert sludge.get_sludge_batch(target, "SB1")["dry_tonnes"] == 10.0
        readings = energy.list_readings(target, "ELEC1")
        assert readings[0]["cost_cents"] == 150000


def test_restore_rejects_non_settlepoint_file(tmp_path: Path) -> None:
    junk = tmp_path / "junk.db"
    junk.write_text("not a database")
    with pytest.raises(DomainError):
        transfer_backup.restore_database(junk, tmp_path / "out.db")
    with pytest.raises(DomainError):
        transfer_backup.restore_database(tmp_path / "missing.db", tmp_path / "out.db")


def test_trade_consent_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        billing.create_customer(source, ACTOR, "ACME", "Acme Foods")
        trade.create_consent(
            source, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2028-12-31", 500.0
        )
        trade.add_consent_limit(source, ACTOR, "TE1", "cod", 1000.0, "mg/L")
        trade_discharges.record_discharge(source, ACTOR, "TE1", "2026-03-01", 420.0)
        trade_discharges.add_discharge_result(
            source, ACTOR, "TE1", "2026-03-01", "cod", 800.0, "mg/L"
        )
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["trade_consents"] == 1
        assert result["imported"]["consent_results"] == 1
        compliance = trade_discharges.consent_compliance(target, "TE1")
        assert compliance["compliant"] is True
        assert compliance["total_flow_m3"] == 420.0


def test_sampling_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        sampling.create_schedule(
            source, ACTOR, "SCH1", "NORTH", "effluent", "bod5", 7, "2026-03-01"
        )
        compliance_samples.create_sample(
            source, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T08:00:00Z", "sam"
        )
        sampling.record_custody(source, ACTOR, "S1", "sam", "lab", "2026-03-01T12:00:00Z")
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["sampling_schedules"] == 1
        assert result["imported"]["custody_events"] == 1
        assert sampling.custody_chain(target, "S1")["current_holder"] == "lab"


def test_renewal_certification_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        compliance.create_permit(
            source, ACTOR, "PER1", "NORTH", "Agency", "2026-01-01", "2027-12-31"
        )
        renewals.create_renewal(source, ACTOR, "REN1", "PER1", "2030-12-31")
        people.create_operator(source, ACTOR, "OP1", "Omar Operator")
        certifications.create_certification(
            source, ACTOR, "CERT1", "OP1", "first_aid", "2026-01-01", "2028-01-01"
        )
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["permit_renewals"] == 1
        assert result["imported"]["operator_certifications"] == 1
        assert renewals.get_renewal(target, "REN1")["status"] == "draft"


def test_manifest_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        sludge.create_sludge_batch(source, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
        manifests.create_manifest(source, ACTOR, "MAN1", "SB1", "Haul Co", "Landfill")
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["sludge_manifests"] == 1
        assert manifests.get_manifest(target, "MAN1")["carrier"] == "Haul Co"


def test_tariff_period_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        energy.create_meter(source, ACTOR, "ELEC1", "NORTH", "Main", "electricity", 12500)
        energy_tariffs.create_tariff_period(
            source, ACTOR, "TP1", "ELEC1", "2026-04-01", 20000, "2026-04-30"
        )
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["energy_tariff_periods"] == 1
        assert energy_tariffs.list_tariff_periods(target, "ELEC1")[0]["code"] == "TP1"


def test_actor_roles_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        permissions.set_role(source, ACTOR, ACTOR, "admin")
        permissions.set_role(source, ACTOR, "bob", "viewer")
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["actor_roles"] == 2
        assert permissions.role_of(target, "bob") == "viewer"


def test_dosing_targets_export_import_round_trip(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        chemicals.create_chemical(source, ACTOR, "FECL3", "Ferric chloride", "kg")
        dosing.set_dosing_target(source, ACTOR, "NORTH", "FECL3", 10.0)
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["partial"] is False
        assert result["imported"]["dosing_targets"] == 1
        assert dosing.get_dosing_target(target, "NORTH", "FECL3")["target_mg_per_l"] == 10.0


def test_import_roles_requires_admin_once_roles_exist(tmp_path: Path) -> None:
    with Store(tmp_path / "a.db") as source:
        permissions.set_role(source, ACTOR, "mallory", "admin")
        bundle = transfer.export_bundle(source)
    with Store(tmp_path / "b.db") as target:
        permissions.set_role(target, "root", "root", "admin")
        permissions.set_role(target, "root", ACTOR, "supervisor")
        result = transfer_import.import_bundle(target, ACTOR, bundle)
        assert result["imported"]["actor_roles"] == 0
        assert result["failure_count"] == 1
        assert "only an admin" in result["failures"][0]["error"]
        assert permissions.role_of(target, "mallory") is None
        # An admin importing the same bundle succeeds.
        result = transfer_import.import_bundle(target, "root", bundle)
        assert result["imported"]["actor_roles"] == 1
        assert permissions.role_of(target, "mallory") == "admin"


def test_export_covers_every_schema_table(store: Store) -> None:
    """A new migration must not silently drop a table from export."""
    schema_tables = {
        str(row["name"])
        for row in store.query_all(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    } - {"schema_version"}  # migration bookkeeping, not operational data
    bundle = transfer.export_bundle(store)
    assert set(bundle["data"]) == schema_tables
    assert len(bundle["data"]) == len(schema_tables)


def test_restore_replaces_atomically_without_temp_files(tmp_path: Path) -> None:
    source = tmp_path / "source.db"
    dest = tmp_path / "dest.db"
    with Store(source) as store:
        plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    with Store(dest) as store:
        plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    result = transfer_backup.restore_database(source, dest)
    assert result["counts"]["plants"] == 1
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".restore-")] == []
    with Store(dest) as restored:
        assert plants.get_plant(restored, "NORTH")["name"] == "North Works"
