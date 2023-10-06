"""Chemical bund inspections against the 110% containment rule.

A bund must hold at least 110% of the largest container inside it,
stay intact, and not quietly fill with rainwater that eats the
capacity it exists for. Inspections record capacity, integrity
and defects with the next due date; the summary takes the latest
inspection per chemical and names undersized, damaged or overdue
bunds before a spill tests them for real.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import chemicals, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

REQUIRED_CAPACITY_FACTOR = 1.1
DEFAULT_INTERVAL_DAYS = 92


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    required = float(row["largest_container_litres"]) * REQUIRED_CAPACITY_FACTOR
    capacity = float(row["bund_capacity_litres"])
    problems = []
    if capacity < required:
        problems.append("undersized")
    if not row["integrity_ok"]:
        problems.append("integrity_failed")
    if row["rainwater_present"]:
        problems.append("rainwater_present")
    if str(row["defects"]).strip():
        problems.append("defects_recorded")
    return {
        "required_capacity_litres": round(required, 1),
        "capacity_ratio": round(capacity / float(row["largest_container_litres"]), 3),
        "problems": problems,
        "passed": not problems,
    }


def record_inspection(
    store: Store,
    actor: str | None,
    code: str,
    chemical_code: str,
    inspected_on: str,
    bund_capacity_litres: float,
    largest_container_litres: float,
    *,
    integrity_ok: bool = True,
    rainwater_present: bool = False,
    defects: str = "",
    interval_days: int = DEFAULT_INTERVAL_DAYS,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(inspected_on, "inspected_on")
    capacity = specs.require_positive(bund_capacity_litres, "bund_capacity_litres")
    largest = specs.require_positive(largest_container_litres, "largest_container_litres")
    if isinstance(interval_days, bool) or not isinstance(interval_days, int) or interval_days < 1:
        raise invalid("interval_days", "must be a positive whole number")
    next_due = day + timedelta(days=interval_days)
    with store.transaction():
        chemical = chemicals.get_chemical(store, chemical_code)
        if store.exists("bund_inspections", code):
            raise duplicate("bund inspection", code)
        store.execute(
            "INSERT INTO bund_inspections (code, chemical_code, inspected_on,"
            " bund_capacity_litres, largest_container_litres, integrity_ok,"
            " rainwater_present, defects, next_due_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                chemical["code"],
                day.isoformat(),
                capacity,
                largest,
                int(integrity_ok),
                int(rainwater_present),
                defects.strip(),
                next_due.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "inspect", "bund", str(chemical["code"]), day.isoformat())
    return get_inspection(store, code)


def get_inspection(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("bund_inspections", "bund inspection", code)
    return {**row, **_verdict(row)}


def list_inspections(store: Store, chemical_code: str | None = None) -> list[dict[str, Any]]:
    chemical = specs.optional_code(chemical_code, "chemical")
    rows = store.list_rows(
        "bund_inspections", "inspected_on DESC, code", {"chemical_code": chemical}
    )
    return [{**row, **_verdict(row)} for row in rows]
