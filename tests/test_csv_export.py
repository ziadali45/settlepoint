"""CSV exports: headers, filters, file permissions, bad datasets."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from settlepoint import billing, compliance, compliance_samples, csv_export
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_flow_csv_export(store: Store, plant: dict[str, object], tmp_path: Path) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 40000.0, 5.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 38000.0, 0.0)
    target = tmp_path / "flow.csv"
    result = csv_export.export_csv(store, "flow", target, plant_code="NORTH", since="2026-03-02")
    assert result["rows"] == 1
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "plant_code,reading_date,flow_m3,rainfall_mm"
    assert lines[1] == "NORTH,2026-03-02,38000.0,0.0"
    assert stat.S_IMODE(target.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)


def test_lab_results_csv_and_bad_dataset(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "S1", "bod5", 12.0, "mg/L")
    target = tmp_path / "lab.csv"
    result = csv_export.export_csv(store, "lab_results", target)
    assert result["rows"] == 1
    assert "S1,effluent" in target.read_text(encoding="utf-8")
    with pytest.raises(DomainError) as exc:
        csv_export.export_csv(store, "users; DROP TABLE plants", tmp_path / "x.csv")
    assert exc.value.code == "invalid_input"
    assert set(csv_export.DATASETS) == {
        "biosolids_qa",
        "blower_observations",
        "calibration",
        "chlorination",
        "chp",
        "clarifiers",
        "cso_forecasts",
        "dewatering",
        "drought_observations",
        "digester",
        "dispatch",
        "dose_trials",
        "energy",
        "filters",
        "flow",
        "flow_meter_checks",
        "flush_events",
        "fog_services",
        "fuel_deliveries",
        "fuel_readings",
        "grit",
        "heat",
        "lab_results",
        "lab_sla",
        "lining",
        "membrane",
        "nutrients",
        "overflows",
        "permit_forecast_snapshots",
        "primary",
        "rdii",
        "recycled",
        "return_liquors",
        "sludge",
        "sludge_age",
        "sludge_allocations",
        "storm_events",
        "thickeners",
        "wet_weather_forecasts",
        "valorisation_dispatches",
        "reuse_assessments",
        "pump_optimisation_runs",
        "chem_supply_deliveries",
        "dispersion_runs",
        "trade_risk_assessments",
        "resilience_assessments",
        "cctv_defects",
        "lab_capacity_days",
        "lab_validation_studies",
        "lab_qc_results",
        "charge_strength_samples",
        "charge_adjustments",
        "charge_reconciliations",
        "storm_return_snapshots",
        "storm_monitor_days",
        "storm_investigations",
        "carbon_ledger",
        "carbon_ledger_lines",
        "abatement_savings",
        "sludge_storage_levels",
        "sludge_logistics_assignments",
        "sediment_surveys",
        "cleansing_package_items",
        "dbp_results",
        "dbp_investigations",
        "toxicity_tests",
        "toxicity_dilutions",
        "toxicity_retests",
        "diffuser_inspections",
        "plume_observations",
        "tide_discharge_windows",
        "rehab_candidates",
        "rehab_schemes",
        "rehab_benefits",
        "permit_limit_terms",
        "permit_percentile_runs",
        "permit_forecast_alerts",
        "hydro_cal_models",
        "hydro_cal_events",
        "hydro_cal_points",
        "hydro_cal_adjustments",
        "hydro_cal_recalibrations",
    }


def test_process_datasets_export_joined_rows(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    from settlepoint import clarifier, grit, sludge_age

    sludge_age.record_reading(store, ACTOR, "NORTH", "2026-03-01", 10000.0, 3000.0, 200.0, 20000.0)
    clarifier.create_clarifier(store, ACTOR, "CL1", "NORTH", "Clarifier 1", 800.0)
    clarifier.record_reading(store, ACTOR, "CL1", "2026-03-01", 19200.0, 3000.0)
    grit.create_unit(store, ACTOR, "G1", "NORTH", "Grit 1", "aerated_channel", 30000.0)
    grit.record_reading(store, ACTOR, "G1", "2026-03-01", 20000.0, 400.0, 10.0)
    for dataset, marker in (
        ("sludge_age", "NORTH,2026-03-01,10000.0,3000.0"),
        ("clarifiers", "NORTH,CL1,2026-03-01,19200.0"),
        ("grit", "NORTH,G1,2026-03-01,20000.0,400.0,10.0"),
    ):
        target = tmp_path / f"{dataset}.csv"
        result = csv_export.export_csv(
            store, dataset, target, plant_code="NORTH", since="2026-03-01"
        )
        assert result["rows"] == 1
        assert marker in target.read_text(encoding="utf-8")
    empty = csv_export.export_csv(store, "filters", tmp_path / "filters.csv", plant_code="NORTH")
    assert empty["rows"] == 0


def test_return_liquors_dataset(store: Store, plant: dict[str, object], tmp_path: Path) -> None:
    from settlepoint import return_liquors

    return_liquors.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        centrate_flow_m3d=200.0,
        centrate_ammonia_mg_l=800.0,
        influent_flow_m3d=20000.0,
        influent_ammonia_mg_l=40.0,
    )
    target = tmp_path / "return_liquors.csv"
    result = csv_export.export_csv(store, "return_liquors", target, plant_code="NORTH")
    assert result["rows"] == 1
    assert "NORTH,2026-03-01,200.0,800.0" in target.read_text(encoding="utf-8")


def test_dose_and_forecast_datasets(store: Store, plant: dict[str, object], tmp_path: Path) -> None:
    from settlepoint import chemicals, dose_opt, permit_watchlist

    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric", "kg", unit_cost_cents=80)
    dose_opt.record_trial(
        store,
        ACTOR,
        "T1",
        "NORTH",
        "FERRIC",
        "total_phosphorus",
        "2026-03-01",
        10.0,
        20000.0,
        6.0,
        1.5,
    )
    compliance.create_permit(store, ACTOR, "PER1", "NORTH", "Agency", "2026-01-01", "2030-12-31")
    compliance.add_permit_limit(store, ACTOR, "PER1", "bod5", 25.0, "mg/L")
    permit_watchlist.add_snapshot(store, ACTOR, "SNAP1", "PER1", "bod5", as_of="2026-03-05")
    trials = tmp_path / "dose_trials.csv"
    result = csv_export.export_csv(store, "dose_trials", trials, plant_code="NORTH")
    assert result["rows"] == 1
    lines = trials.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("plant_code,code,chemical_code,parameter,trialled_on")
    assert lines[1] == "NORTH,T1,FERRIC,total_phosphorus,2026-03-01,10.0,20000.0,6.0,1.5,15.0"
    snapshots = tmp_path / "snapshots.csv"
    result = csv_export.export_csv(
        store, "permit_forecast_snapshots", snapshots, since="2026-03-01"
    )
    assert result["rows"] == 1
    assert "NORTH,SNAP1,PER1,bod5,daily,2026-03-05,25.0" in snapshots.read_text(encoding="utf-8")
    empty = csv_export.export_csv(store, "dose_trials", tmp_path / "empty.csv", since="2027-01-01")
    assert empty["rows"] == 0


def test_calibration_and_rdii_datasets(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    from settlepoint import calibration, network, network_assets, rdii

    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    calibration.record_observation(
        store, ACTOR, "O1", "P1", "2026-03-01", "flow_survey", 100.0, 120.0
    )
    rdii.record_day(store, ACTOR, "NE", "2026-03-01", 2600.0, 10.0, 3900.0)
    calib = csv_export.export_csv(
        store, "calibration", tmp_path / "calibration.csv", plant_code="NORTH"
    )
    assert calib["rows"] == 1
    assert "NORTH,NE,P1,O1,2026-03-01,flow_survey,100.0,120.0" in (
        tmp_path / "calibration.csv"
    ).read_text(encoding="utf-8")
    flows = csv_export.export_csv(store, "rdii", tmp_path / "rdii.csv", since="2026-03-02")
    assert flows["rows"] == 0
    flows = csv_export.export_csv(store, "rdii", tmp_path / "rdii.csv", plant_code="NORTH")
    assert flows["rows"] == 1
    assert "NORTH,NE,2026-03-01,2600.0,10.0,3900.0" in (tmp_path / "rdii.csv").read_text(
        encoding="utf-8"
    )
