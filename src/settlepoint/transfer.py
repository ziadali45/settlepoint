"""JSON export/import and database backup/restore.

Import runs in one transaction with a savepoint per row: a bad row is
reported and skipped, good rows still land, and the caller sees the partial
result explicitly instead of a silent success.

The export table order below respects foreign keys so an import can
replay it directly. Column lists are read from the live schema
(``Store.table_columns``) rather than maintained by hand, so a new
migration column is exported automatically instead of drifting.
Every table is exported, including the audit log and the chemical
movement ledger; on import those append-only ledgers receive fresh
surrogate ids in bundle order. Rows are inserted as stored rather
than replayed through domain functions, so the schema's CHECK and
foreign-key constraints, the bundle JSON Schema and the per-row
validation are the invariant boundary for a restore.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from settlepoint import __version__, specs
from settlepoint.errors import DomainError, invalid
from settlepoint.store import SCHEMA_VERSION, Store, require_actor

_TABLE_ORDER: tuple[str, ...] = (
    "plants",
    "process_units",
    "assets",
    "permits",
    "permit_limits",
    "samples",
    "lab_results",
    "chemicals",
    "chemical_stock",
    "chemical_movements",
    "work_orders",
    "incidents",
    "operators",
    "shifts",
    "flow_readings",
    "catchments",
    "manholes",
    "pipe_segments",
    "pipe_inspections",
    "overflow_events",
    "sludge_batches",
    "energy_meters",
    "energy_readings",
    "energy_tariff_periods",
    "customers",
    "trade_consents",
    "consent_limits",
    "consent_discharges",
    "consent_results",
    "sampling_schedules",
    "custody_events",
    "permit_renewals",
    "operator_certifications",
    "sludge_manifests",
    "invoices",
    "invoice_lines",
    "actor_roles",
    "dosing_targets",
    "storm_events",
    "consent_tariffs",
    "consent_charges",
    "spc_baselines",
    "work_order_labour",
    "work_order_parts",
    "invoice_payments",
    "alarms",
    "condition_assessments",
    "shift_handovers",
    "purchase_orders",
    "purchase_order_lines",
    "corrective_actions",
    "budgets",
    "budget_actuals",
    "sensors",
    "sensor_readings",
    "tankers",
    "tanker_jobs",
    "odour_complaints",
    "pump_runs",
    "land_fields",
    "field_applications",
    "qa_checks",
    "generator_tests",
    "entry_permits",
    "uv_readings",
    "screenings_loads",
    "bund_inspections",
    "septage_loads",
    "flood_defences",
    "water_outlets",
    "outlet_flushes",
    "lifting_equipment",
    "lifting_examinations",
    "noise_readings",
    "vibration_readings",
    "fire_call_points",
    "fire_tests",
    "digester_readings",
    "chemical_deliveries",
    "recycled_water",
    "chlorination_readings",
    "dewatering_runs",
    "chp_runs",
    "nutrient_targets",
    "nutrient_readings",
    "storm_tanks",
    "storm_tank_events",
    "flow_meters",
    "flow_meter_checks",
    "membrane_trains",
    "membrane_readings",
    "membrane_cleans",
    "grease_traps",
    "fog_inspections",
    "fog_services",
    "lining_projects",
    "lining_runs",
    "lining_qa_tests",
    "lab_sla_policies",
    "lab_jobs",
    "sludge_age_readings",
    "clarifiers",
    "clarifier_readings",
    "tertiary_filters",
    "tertiary_filter_readings",
    "tertiary_filter_backwashes",
    "primary_tanks",
    "primary_tank_readings",
    "thickeners",
    "thickener_readings",
    "training_courses",
    "training_enrolments",
    "grit_units",
    "grit_readings",
    "grit_removals",
    "return_liquor_readings",
    "receiving_sites",
    "receiving_limits",
    "receiving_readings",
    "dose_trials",
    "permit_forecast_snapshots",
    "calibration_observations",
    "pipe_roughness_adjustments",
    "catchment_daily_flows",
    "sludge_outlets",
    "sludge_route_plans",
    "sludge_route_allocations",
    "wet_weather_profiles",
    "wet_weather_forecasts",
    "chp_units",
    "chp_unit_curve",
    "dispatch_plans",
    "dispatch_slots",
    "dispatch_actuals",
    "heat_sources",
    "heat_sinks",
    "heat_days",
    "drought_plans",
    "drought_observations",
    "drought_stage_changes",
    "cso_profiles",
    "cso_forecasts",
    "blowers",
    "blower_observations",
    "biosolids_qa_samples",
    "biosolids_batch_decisions",
    "flush_routes",
    "flush_route_segments",
    "sediment_observations",
    "flush_events",
    "fuel_tanks",
    "fuel_readings",
    "fuel_deliveries",
    "fuel_consumption",
    "fuel_quality_tests",
    "valorisation_outlets",
    "valorisation_batches",
    "valorisation_dispatches",
    "reuse_tiers",
    "reuse_tier_limits",
    "reuse_schemes",
    "reuse_assessments",
    "reuse_assessment_results",
    "reuse_incidents",
    "pump_stations",
    "pump_duty_points",
    "pump_curve_points",
    "pump_tariff_windows",
    "pump_optimisation_runs",
    "pump_run_selections",
    "chem_suppliers",
    "chem_supply_contracts",
    "chem_supply_deliveries",
    "odour_sources",
    "odour_receptors",
    "odour_scenarios",
    "odour_dispersion_runs",
    "odour_mitigations",
    "trade_risk_assessments",
    "trade_risk_inspections",
    "resilience_assessments",
    "climate_exposures",
    "adaptation_options",
    "resilience_plans",
    "resilience_plan_actions",
    "cctv_surveys",
    "cctv_defects",
    "lab_resources",
    "lab_analysts",
    "lab_analyst_skills",
    "lab_shifts",
    "lab_capacity_days",
    "lab_methods",
    "lab_validation_studies",
    "lab_uncertainty_budgets",
    "lab_uncertainty_components",
    "lab_qc_results",
    "charge_sampling_campaigns",
    "charge_strength_samples",
    "charge_adjustments",
    "charge_reconciliations",
    "storm_targets",
    "storm_return_periods",
    "storm_return_snapshots",
    "storm_monitor_days",
    "storm_return_checks",
    "storm_investigations",
    "emission_factors",
    "carbon_budgets",
    "abatement_projects",
    "abatement_savings",
    "carbon_ledger_months",
    "carbon_ledger_lines",
    "sludge_storage_units",
    "sludge_storage_levels",
    "sludge_haul_vehicles",
    "sludge_vehicle_availability",
    "sludge_logistics_runs",
    "sludge_logistics_assignments",
    "sediment_campaigns",
    "sediment_surveys",
    "cleansing_packages",
    "cleansing_package_items",
    "dbp_locations",
    "dbp_results",
    "dbp_investigations",
    "toxicity_programmes",
    "toxicity_tests",
    "toxicity_dilutions",
    "toxicity_retests",
    "outfalls",
    "diffuser_inspections",
    "plume_observations",
    "outfall_campaigns",
    "outfall_campaign_tasks",
    "tide_discharge_windows",
    "rehab_candidates",
    "rehab_programmes",
    "rehab_schemes",
    "rehab_method_options",
    "rehab_verifications",
    "rehab_benefits",
    "permit_limit_terms",
    "permit_percentile_runs",
    "permit_run_verifications",
    "permit_forecast_alerts",
    "hydro_cal_models",
    "hydro_cal_events",
    "hydro_cal_points",
    "hydro_cal_adjustments",
    "hydro_cal_recalibrations",
    "audit_log",
)

EXPORT_FORMAT = "settlepoint-export"
EXPORT_VERSION = 1

# Declared shape of an export bundle, checked with jsonschema before any
# row is applied. Table and column names stay with the explicit checks in
# ``import_bundle``/``_validate_row`` (they come from the live schema);
# this schema pins the envelope and the table/row/cell structure. Cell
# values are scalars only, matching what SQLite columns can hold.
EXPORT_BUNDLE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Settlepoint export bundle",
    "type": "object",
    "additionalProperties": False,
    "required": ["format", "format_version", "data"],
    "properties": {
        "format": {"const": EXPORT_FORMAT},
        "format_version": {"type": "integer", "minimum": 1},
        "app_version": {"type": "string"},
        "schema_version": {"type": "integer", "minimum": 0},
        "exported_at": {"type": "string"},
        "data": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": ["string", "number", "boolean", "null"]},
                },
            },
        },
    },
}
Draft202012Validator.check_schema(EXPORT_BUNDLE_SCHEMA)
_BUNDLE_VALIDATOR = Draft202012Validator(EXPORT_BUNDLE_SCHEMA)


def _validate_bundle_schema(bundle: dict[str, Any]) -> None:
    errors = sorted(
        _BUNDLE_VALIDATOR.iter_errors(bundle),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if not errors:
        return
    first = errors[0]
    location = ".".join(str(part) for part in first.absolute_path) or "bundle"
    # Build the message from the location and failed check only; the
    # library message embeds the offending value, which can be a whole
    # table of operational data.
    raise invalid(
        "bundle", f"does not match export schema at {location}: failed {first.validator!r} check"
    )


def export_bundle(store: Store) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for table in _TABLE_ORDER:
        columns = store.table_columns(table)
        data[table] = store.query_all(f"SELECT {', '.join(columns)} FROM {table}")
    return {
        "format": EXPORT_FORMAT,
        "format_version": EXPORT_VERSION,
        "app_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "exported_at": specs.format_datetime(specs.now_utc()),
        "data": data,
    }


def write_export(store: Store, path: str | Path) -> dict[str, Any]:
    bundle = export_bundle(store)
    target = Path(path)
    target.write_text(json.dumps(bundle, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    target.chmod(0o600)
    counts = {table: len(rows) for table, rows in bundle["data"].items()}
    return {"path": str(target), "counts": counts, "total_rows": sum(counts.values())}


def _validate_row(table: str, columns: tuple[str, ...], row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise invalid(table, "each row must be an object")
    unknown = sorted(set(row) - set(columns))
    if unknown:
        raise invalid(table, f"unknown fields: {', '.join(unknown)}")
    missing = [column for column in columns if column not in row]
    if missing:
        raise invalid(table, f"missing fields: {', '.join(missing)}")
    return row


def import_bundle(store: Store, actor: str | None, bundle: Any) -> dict[str, Any]:
    actor = require_actor(actor)
    if not isinstance(bundle, dict):
        raise invalid("bundle", "must be a JSON object")
    if bundle.get("format") != EXPORT_FORMAT:
        raise invalid("format", f"must be {EXPORT_FORMAT!r}")
    if bundle.get("format_version") != EXPORT_VERSION:
        raise invalid("format_version", f"unsupported: {bundle.get('format_version')!r}")
    _validate_bundle_schema(bundle)
    data = bundle.get("data")
    if not isinstance(data, dict):
        raise invalid("data", "must be an object of table rows")
    unknown_tables = sorted(set(data) - set(_TABLE_ORDER))
    if unknown_tables:
        raise invalid("data", f"unknown tables: {', '.join(unknown_tables)}")

    # Role rows are privilege grants, not ordinary data: once roles
    # exist, only an admin may import them, so a supervisor-level
    # import cannot mint an admin. Bootstrap imports (no roles yet)
    # may still seed them, mirroring restore authorisation.
    role_rows = data.get("actor_roles") or []
    may_import_roles = True
    if role_rows:
        existing = store.query_one_required("SELECT COUNT(*) AS n FROM actor_roles")
        if int(existing["n"]) > 0:
            own = store.query_one("SELECT role FROM actor_roles WHERE actor = ?", (actor,))
            may_import_roles = bool(own and own["role"] == "admin")

    imported: dict[str, int] = {}
    failures: list[dict[str, Any]] = []
    with store.transaction():
        for table in _TABLE_ORDER:
            columns = store.table_columns(table)
            rows = data.get(table, [])
            if not isinstance(rows, list):
                raise invalid(table, "must be a list of rows")
            imported[table] = 0
            # Append-only ledgers carry surrogate ids that mean nothing
            # outside their home database; importing assigns fresh ids
            # in bundle order instead of colliding with existing rows.
            insert_columns = (
                tuple(column for column in columns if column != "id")
                if table in ("audit_log", "chemical_movements")
                else columns
            )
            placeholders = ", ".join("?" for _ in insert_columns)
            sql = f"INSERT INTO {table} ({', '.join(insert_columns)}) VALUES ({placeholders})"
            for index, raw in enumerate(rows):
                if table == "actor_roles" and not may_import_roles:
                    failures.append(
                        {
                            "table": table,
                            "row": index,
                            "error": "permission_denied: only an admin may import actor roles",
                        }
                    )
                    continue
                try:
                    with store.savepoint("import_row"):
                        row = _validate_row(table, columns, raw)
                        store.execute(sql, tuple(row[column] for column in insert_columns))
                except (DomainError, sqlite3.IntegrityError) as exc:
                    failures.append({"table": table, "row": index, "error": str(exc)})
                else:
                    imported[table] += 1
        store.audit(
            actor,
            "import",
            "database",
            "bundle",
            f"rows={sum(imported.values())} failures={len(failures)}",
        )
    return {
        "imported": imported,
        "imported_rows": sum(imported.values()),
        "failures": failures,
        "failure_count": len(failures),
        "partial": bool(failures),
    }


def read_import(store: Store, actor: str | None, path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        raise DomainError("not_found", f"import file {source} does not exist")
    try:
        bundle = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise invalid("bundle", f"not valid JSON: {exc.msg}") from None
    return import_bundle(store, actor, bundle)


def backup_database(store: Store, destination: str | Path) -> dict[str, Any]:
    if str(store.path) == ":memory:":
        raise invalid("db", "cannot back up an in-memory database")
    target = Path(destination)
    if target.resolve() == store.path.resolve():
        raise invalid("destination", "must differ from the live database")
    store.backup_to(target)
    target.chmod(0o600)
    check = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    try:
        result = str(check.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        check.close()
    if result != "ok":
        raise DomainError("backup_failed", f"backup integrity check: {result}")
    return {"path": str(target), "bytes": target.stat().st_size, "integrity": result}


def restore_database(source: str | Path, destination: str | Path) -> dict[str, Any]:
    src = Path(source)
    dest = Path(destination)
    if not src.is_file():
        raise DomainError("not_found", f"backup file {src} does not exist")
    check = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        result = str(check.execute("PRAGMA integrity_check").fetchone()[0])
        tables = {
            str(row[0])
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    except sqlite3.DatabaseError as exc:
        raise invalid("source", f"not a valid database: {exc}") from None
    finally:
        check.close()
    if result != "ok":
        raise invalid("source", f"integrity check failed: {result}")
    if "plants" not in tables or "schema_version" not in tables:
        raise invalid("source", "not a Settlepoint database")
    # Copy beside the destination and rename over it, so a crash
    # mid-copy never leaves a truncated live database.
    dest.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".restore-", suffix=".tmp")
    os.close(handle)
    tmp = Path(tmp_name)
    try:
        shutil.copyfile(src, tmp)
        tmp.chmod(0o600)
        tmp.replace(dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    with Store(dest) as restored:
        counts = {
            table: int((restored.query_one(f"SELECT COUNT(*) AS n FROM {table}") or {})["n"])
            for table in _TABLE_ORDER
        }
    return {"path": str(dest), "counts": counts, "total_rows": sum(counts.values())}
