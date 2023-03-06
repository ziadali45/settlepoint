"""Database health and status reporting.

The health check answers one question for operators and container
healthchecks: can this database be trusted right now? It verifies
SQLite integrity, foreign-key consistency, and schema currency, and
reports table sizes so growth is visible before it becomes a problem.
"""

from __future__ import annotations

import re
from typing import Any

from settlepoint import __version__
from settlepoint.store import SCHEMA_VERSION, Store

_TABLE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_INTERNAL_TABLES = {"schema_version", "sqlite_sequence"}


def table_counts(store: Store) -> dict[str, int]:
    """Row count per application table, in table-name order."""
    rows = store.query_all("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
    counts: dict[str, int] = {}
    for row in rows:
        name = str(row["name"])
        if name in _INTERNAL_TABLES or not _TABLE_NAME.match(name):
            continue
        # The identifier comes from sqlite_master and passed the strict
        # pattern above; it is never caller input.
        counted = store.query_one(f"SELECT COUNT(*) AS n FROM {name}")
        counts[name] = int(counted["n"]) if counted else 0
    return counts


def health_report(store: Store) -> dict[str, Any]:
    integrity = store.integrity_check()
    violations = store.foreign_key_violations()
    schema = store.schema_version()
    counts = table_counts(store)
    checks = {
        "integrity": integrity == "ok",
        "foreign_keys": violations == 0,
        "schema_current": schema == SCHEMA_VERSION,
    }
    healthy = all(checks.values())
    return {
        "status": "ok" if healthy else "degraded",
        "version": __version__,
        "database": str(store.path),
        "schema_version": schema,
        "supported_schema_version": SCHEMA_VERSION,
        "integrity": integrity,
        "foreign_key_violations": violations,
        "journal_mode": store.pragma_value("journal_mode"),
        "page_count": int(store.pragma_value("page_count")),
        "freelist_pages": int(store.pragma_value("freelist_count")),
        "tables": counts,
        "total_rows": sum(counts.values()),
        "checks": checks,
    }
