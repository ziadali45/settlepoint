"""Database backup and restore.

A backup is integrity-checked before it is reported, and a
restore validates its source, then copies beside the destination
and renames over it so a crash mid-copy never leaves a truncated
live database.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from settlepoint.errors import DomainError, invalid
from settlepoint.store import Store
from settlepoint.transfer import TABLE_ORDER

__all__ = ["backup_database", "restore_database"]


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
            for table in TABLE_ORDER
        }
    return {"path": str(dest), "counts": counts, "total_rows": sum(counts.values())}
