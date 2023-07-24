"""JSON export/import and database backup/restore.

Import runs in one transaction with a savepoint per row: a bad row is
reported and skipped, good rows still land, and the caller sees the partial
result explicitly instead of a silent success.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from settlepoint import __version__, specs
from settlepoint.errors import DomainError, invalid
from settlepoint.store import SCHEMA_VERSION, Store, require_actor

# Export order respects foreign keys so an import can replay it directly.
_TABLES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("plants", ("code", "name", "design_flow_m3d", "status", "created_at")),
    (
        "process_units",
        ("code", "plant_code", "name", "kind", "capacity_m3d", "status", "created_at"),
    ),
    (
        "assets",
        (
            "code",
            "plant_code",
            "unit_code",
            "name",
            "kind",
            "criticality",
            "status",
            "installed_on",
            "next_service_on",
            "created_at",
            "purchase_cost_cents",
            "residual_value_cents",
            "useful_life_years",
            "replacement_cost_cents",
        ),
    ),
    (
        "permits",
        ("code", "plant_code", "authority", "issued_on", "expires_on", "status", "created_at"),
    ),
    ("permit_limits", ("permit_code", "parameter", "limit_value", "unit", "averaging")),
    (
        "samples",
        ("code", "plant_code", "unit_code", "point", "sampled_at", "sampler", "created_at"),
    ),
    ("lab_results", ("sample_code", "parameter", "value", "unit", "method")),
    ("chemicals", ("code", "name", "unit", "reorder_level", "unit_cost_cents", "created_at")),
    ("chemical_stock", ("plant_code", "chemical_code", "quantity")),
    (
        "work_orders",
        (
            "code",
            "plant_code",
            "asset_code",
            "title",
            "priority",
            "status",
            "due_on",
            "assignee",
            "cost_cents",
            "created_at",
            "completed_at",
            "estimate_cents",
        ),
    ),
    (
        "incidents",
        (
            "code",
            "plant_code",
            "title",
            "severity",
            "status",
            "description",
            "resolution",
            "opened_at",
            "closed_at",
        ),
    ),
    ("operators", ("code", "name", "licence_level", "active", "created_at")),
    (
        "shifts",
        ("code", "plant_code", "operator_code", "role", "starts_at", "ends_at", "created_at"),
    ),
    ("flow_readings", ("plant_code", "reading_date", "flow_m3", "rainfall_mm")),
    (
        "catchments",
        ("code", "plant_code", "name", "area_ha", "population_equivalent", "status", "created_at"),
    ),
    (
        "manholes",
        (
            "code",
            "catchment_code",
            "location",
            "depth_m",
            "cover_level_m",
            "invert_level_m",
            "status",
            "created_at",
        ),
    ),
    (
        "pipe_segments",
        (
            "code",
            "catchment_code",
            "upstream_manhole_code",
            "downstream_manhole_code",
            "diameter_mm",
            "length_m",
            "material",
            "status",
            "installed_on",
            "created_at",
        ),
    ),
    (
        "pipe_inspections",
        (
            "code",
            "pipe_code",
            "inspected_on",
            "method",
            "condition_grade",
            "defects",
            "inspector",
            "next_due_on",
            "created_at",
        ),
    ),
    (
        "overflow_events",
        (
            "code",
            "catchment_code",
            "manhole_code",
            "started_at",
            "ended_at",
            "estimated_volume_m3",
            "cause",
            "receiving_water",
            "status",
            "created_at",
        ),
    ),
    (
        "sludge_batches",
        (
            "code",
            "plant_code",
            "unit_code",
            "produced_on",
            "wet_tonnes",
            "dry_solids_pct",
            "status",
            "disposal_route",
            "disposed_on",
            "contractor",
            "cost_cents",
            "created_at",
        ),
    ),
    (
        "energy_meters",
        ("code", "plant_code", "name", "kind", "unit", "tariff_millicents_per_unit", "created_at"),
    ),
    ("energy_readings", ("meter_code", "reading_date", "consumption", "cost_cents")),
    (
        "energy_tariff_periods",
        ("code", "meter_code", "starts_on", "ends_on", "tariff_millicents_per_unit", "created_at"),
    ),
    ("customers", ("code", "name", "created_at")),
    (
        "trade_consents",
        (
            "code",
            "customer_code",
            "plant_code",
            "issued_on",
            "expires_on",
            "max_daily_flow_m3",
            "status",
            "created_at",
        ),
    ),
    ("consent_limits", ("consent_code", "parameter", "limit_value", "unit")),
    ("consent_discharges", ("consent_code", "discharge_date", "flow_m3")),
    ("consent_results", ("consent_code", "discharge_date", "parameter", "value", "unit")),
    (
        "sampling_schedules",
        (
            "code",
            "plant_code",
            "point",
            "parameter",
            "frequency_days",
            "starts_on",
            "next_due_on",
            "active",
            "created_at",
        ),
    ),
    (
        "custody_events",
        (
            "id",
            "sample_code",
            "handed_from",
            "handed_to",
            "handed_at",
            "condition",
            "seal_code",
            "note",
            "actor",
            "created_at",
        ),
    ),
    (
        "permit_renewals",
        (
            "code",
            "permit_code",
            "status",
            "submitted_on",
            "requested_expires_on",
            "decision_on",
            "note",
            "created_at",
        ),
    ),
    (
        "operator_certifications",
        ("code", "operator_code", "kind", "issuer", "issued_on", "expires_on", "created_at"),
    ),
    (
        "sludge_manifests",
        (
            "code",
            "batch_code",
            "carrier",
            "vehicle",
            "destination",
            "status",
            "departed_at",
            "arrived_at",
            "received_wet_tonnes",
            "note",
            "created_at",
        ),
    ),
    (
        "invoices",
        (
            "code",
            "customer_code",
            "period_start",
            "period_end",
            "status",
            "total_cents",
            "created_at",
            "due_on",
            "paid_cents",
        ),
    ),
    (
        "invoice_lines",
        ("invoice_code", "line_no", "description", "quantity", "unit_price_cents", "amount_cents"),
    ),
    ("actor_roles", ("actor", "role", "created_at", "updated_at")),
    (
        "dosing_targets",
        (
            "plant_code",
            "chemical_code",
            "target_mg_per_l",
            "tolerance_pct",
            "created_at",
            "updated_at",
        ),
    ),
    (
        "storm_events",
        (
            "code",
            "plant_code",
            "name",
            "started_at",
            "ended_at",
            "rainfall_mm",
            "peak_flow_m3d",
            "status",
            "created_at",
        ),
    ),
    (
        "consent_tariffs",
        (
            "consent_code",
            "fixed_cents",
            "reception_cents_per_m3",
            "volume_cents_per_m3",
            "bod_cents_per_kg",
            "ss_cents_per_kg",
            "reference_bod_mg_l",
            "reference_ss_mg_l",
            "exceedance_surcharge_pct",
            "created_at",
            "updated_at",
        ),
    ),
    (
        "consent_charges",
        (
            "code",
            "consent_code",
            "period_start",
            "period_end",
            "volume_m3",
            "bod_kg",
            "ss_kg",
            "fixed_cents",
            "variable_cents",
            "surcharge_cents",
            "total_cents",
            "status",
            "invoice_code",
            "created_at",
        ),
    ),
    (
        "spc_baselines",
        (
            "plant_code",
            "point",
            "parameter",
            "mean_value",
            "stddev_value",
            "sample_count",
            "window_start",
            "window_end",
            "set_by",
            "created_at",
            "updated_at",
        ),
    ),
    (
        "work_order_labour",
        (
            "id",
            "work_order_code",
            "operator_code",
            "worked_on",
            "hours",
            "rate_cents_per_hour",
            "cost_cents",
            "note",
            "actor",
            "created_at",
        ),
    ),
    (
        "work_order_parts",
        (
            "id",
            "work_order_code",
            "description",
            "quantity",
            "unit_cost_cents",
            "cost_cents",
            "supplier",
            "actor",
            "created_at",
        ),
    ),
    (
        "invoice_payments",
        (
            "code",
            "invoice_code",
            "paid_on",
            "amount_cents",
            "method",
            "reference",
            "actor",
            "created_at",
        ),
    ),
    (
        "alarms",
        (
            "code",
            "plant_code",
            "asset_code",
            "severity",
            "source",
            "message",
            "status",
            "raised_at",
            "acknowledged_at",
            "acknowledged_by",
            "cleared_at",
            "cleared_by",
            "shelved_until",
            "created_at",
        ),
    ),
    (
        "condition_assessments",
        (
            "code",
            "asset_code",
            "assessed_on",
            "grade",
            "inspector",
            "notes",
            "created_at",
        ),
    ),
    (
        "shift_handovers",
        (
            "code",
            "plant_code",
            "shift_on",
            "shift_name",
            "outgoing",
            "incoming",
            "summary",
            "open_issues",
            "status",
            "acknowledged_at",
            "created_at",
        ),
    ),
    (
        "purchase_orders",
        (
            "code",
            "plant_code",
            "supplier",
            "status",
            "ordered_on",
            "expected_on",
            "received_on",
            "created_at",
        ),
    ),
    (
        "purchase_order_lines",
        (
            "order_code",
            "line_no",
            "chemical_code",
            "quantity",
            "unit_cost_cents",
            "received_quantity",
        ),
    ),
    (
        "corrective_actions",
        (
            "code",
            "plant_code",
            "incident_code",
            "title",
            "owner",
            "due_on",
            "status",
            "completed_on",
            "evidence",
            "created_at",
        ),
    ),
    (
        "budgets",
        (
            "code",
            "plant_code",
            "category",
            "period",
            "amount_cents",
            "created_at",
        ),
    ),
    (
        "budget_actuals",
        (
            "code",
            "plant_code",
            "category",
            "spent_on",
            "amount_cents",
            "description",
            "created_at",
        ),
    ),
)

EXPORT_FORMAT = "settlepoint-export"
EXPORT_VERSION = 1


def export_bundle(store: Store) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for table, columns in _TABLES:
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
    data = bundle.get("data")
    if not isinstance(data, dict):
        raise invalid("data", "must be an object of table rows")
    unknown_tables = sorted(set(data) - {table for table, _ in _TABLES})
    if unknown_tables:
        raise invalid("data", f"unknown tables: {', '.join(unknown_tables)}")

    imported: dict[str, int] = {}
    failures: list[dict[str, Any]] = []
    with store.transaction():
        for table, columns in _TABLES:
            rows = data.get(table, [])
            if not isinstance(rows, list):
                raise invalid(table, "must be a list of rows")
            imported[table] = 0
            placeholders = ", ".join("?" for _ in columns)
            sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
            for index, raw in enumerate(rows):
                try:
                    with store.savepoint("import_row"):
                        row = _validate_row(table, columns, raw)
                        store.execute(sql, tuple(row[column] for column in columns))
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
    # sqlite3 backup API gives a consistent copy even under WAL.
    dest = sqlite3.connect(target)
    try:
        store._conn.backup(dest)
    finally:
        dest.close()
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
    shutil.copyfile(src, dest)
    dest.chmod(0o600)
    with Store(dest) as restored:
        counts = {
            table: int((restored.query_one(f"SELECT COUNT(*) AS n FROM {table}") or {})["n"])
            for table, _ in _TABLES
        }
    return {"path": str(dest), "counts": counts, "total_rows": sum(counts.values())}
