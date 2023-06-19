"""Schema migrations: fresh databases and upgrades preserve data."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from settlepoint.store import SCHEMA_VERSION, Store


def _table_names(store: Store) -> set[str]:
    return {
        str(row["name"])
        for row in store.query_all("SELECT name FROM sqlite_master WHERE type = 'table'")
    }


def test_fresh_database_is_at_current_schema(tmp_path: Path) -> None:
    with Store(tmp_path / "fresh.db") as store:
        assert store.schema_version() == SCHEMA_VERSION
        tables = _table_names(store)
        assert {"catchments", "manholes", "pipe_segments"} <= tables
        assert {"pipe_inspections", "overflow_events"} <= tables
        assert {"sludge_batches", "energy_meters", "energy_readings"} <= tables
        assert {"trade_consents", "consent_limits"} <= tables
        assert {"consent_discharges", "consent_results"} <= tables
        assert {"sampling_schedules", "custody_events"} <= tables
        assert {"permit_renewals", "operator_certifications"} <= tables
        assert {
            "sludge_manifests",
            "energy_tariff_periods",
            "actor_roles",
            "dosing_targets",
        } <= tables


def test_upgrade_from_v1_preserves_existing_rows(tmp_path: Path) -> None:
    path = tmp_path / "v1.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
    conn.execute("INSERT INTO schema_version (version) VALUES (1)")
    conn.execute(
        "CREATE TABLE plants (code TEXT PRIMARY KEY, name TEXT NOT NULL,"
        " design_flow_m3d REAL NOT NULL, status TEXT NOT NULL DEFAULT 'active',"
        " created_at TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO plants VALUES ('NORTH', 'North Works', 42000, 'active',"
        " '2026-01-01T00:00:00Z')"
    )
    # A real v1 database has the full v1 schema; later migrations alter
    # existing tables (v6 asset financials, v15 work-order estimates).
    conn.execute(
        "CREATE TABLE assets (code TEXT PRIMARY KEY, plant_code TEXT NOT NULL,"
        " unit_code TEXT, name TEXT NOT NULL, kind TEXT NOT NULL,"
        " criticality TEXT NOT NULL DEFAULT 'medium',"
        " status TEXT NOT NULL DEFAULT 'operational', installed_on TEXT,"
        " next_service_on TEXT, created_at TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE work_orders (code TEXT PRIMARY KEY, plant_code TEXT NOT NULL,"
        " asset_code TEXT, title TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',"
        " status TEXT NOT NULL DEFAULT 'open', due_on TEXT,"
        " assignee TEXT NOT NULL DEFAULT '', cost_cents INTEGER NOT NULL DEFAULT 0,"
        " created_at TEXT NOT NULL, completed_at TEXT)"
    )
    conn.execute(
        "CREATE TABLE invoices (code TEXT PRIMARY KEY, customer_code TEXT NOT NULL,"
        " period_start TEXT NOT NULL, period_end TEXT NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'draft',"
        " total_cents INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)"
    )
    conn.commit()
    conn.close()

    with Store(path) as store:
        assert store.schema_version() == SCHEMA_VERSION
        plant = store.query_one("SELECT * FROM plants WHERE code = 'NORTH'")
        assert plant is not None
        assert plant["name"] == "North Works"
        assert "catchments" in _table_names(store)


def test_reopening_current_database_is_a_no_op(tmp_path: Path) -> None:
    path = tmp_path / "again.db"
    with Store(path) as store:
        first = store.schema_version()
    with Store(path) as store:
        assert store.schema_version() == first == SCHEMA_VERSION
        assert store.integrity_check() == "ok"


def test_asset_financial_columns_exist(tmp_path: Path) -> None:
    with Store(tmp_path / "fresh.db") as store:
        columns = {str(row["name"]) for row in store.query_all("PRAGMA table_info(assets)")}
        assert {
            "purchase_cost_cents",
            "residual_value_cents",
            "useful_life_years",
            "replacement_cost_cents",
        } <= columns
