"""JSON import of a whole-database export bundle.

Import runs in one transaction with a savepoint per row: a bad row is
reported and skipped, good rows still land, and the caller sees the
partial result explicitly instead of a silent success. Rows are
inserted as stored rather than replayed through domain functions, so
the schema's CHECK and foreign-key constraints, the bundle JSON
Schema and the per-row validation are the invariant boundary for a
restore. The export side and the table order live in ``transfer``.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from settlepoint.errors import DomainError, invalid
from settlepoint.store import Store, require_actor
from settlepoint.transfer import TABLE_ORDER
from settlepoint.transfer_schema import EXPORT_FORMAT, EXPORT_VERSION, validate_bundle_schema

__all__ = ["import_bundle", "read_import"]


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
    validate_bundle_schema(bundle)
    data = bundle.get("data")
    if not isinstance(data, dict):
        raise invalid("data", "must be an object of table rows")
    unknown_tables = sorted(set(data) - set(TABLE_ORDER))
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
        for table in TABLE_ORDER:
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
