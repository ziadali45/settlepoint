"""Shift handover: what the next crew must know, acknowledged.

Most operational knowledge dies at shift change. A handover records
the outgoing crew's summary and open issues, snapshots the live
operational state at that moment (active alarms, open work orders,
open incidents, stock below reorder), and stays open until the
incoming crew acknowledges it. An unacknowledged handover is a
visible gap, not a silent one: the digest counts them.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor


def _snapshot(store: Store, plant_code: str) -> dict[str, Any]:
    def count(sql: str) -> int:
        row = store.query_one_required(sql, (plant_code,))
        return int(next(iter(row.values())) or 0)

    return {
        "active_alarms": count(
            "SELECT COUNT(*) FROM alarms WHERE plant_code = ? AND status = 'active'"
        ),
        "open_work_orders": count(
            "SELECT COUNT(*) FROM work_orders WHERE plant_code = ?"
            " AND status IN ('open', 'in_progress', 'on_hold')"
        ),
        "open_incidents": count(
            "SELECT COUNT(*) FROM incidents WHERE plant_code = ? AND status != 'closed'"
        ),
        "stock_below_reorder": count(
            "SELECT COUNT(*) FROM chemical_stock s"
            " JOIN chemicals c ON c.code = s.chemical_code"
            " WHERE s.plant_code = ? AND s.quantity < c.reorder_level"
        ),
    }


def create_handover(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    shift_on: str,
    outgoing: str,
    *,
    shift_name: str = "day",
    incoming: str = "",
    summary: str = "",
    open_issues: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(shift_on, "shift_on")
    shift_name = specs.require_choice(shift_name, specs.SHIFT_NAMES, "shift_name")
    outgoing = specs.require_text(outgoing, "outgoing")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("shift_handovers", code):
            raise duplicate("shift handover", code)
        store.execute(
            "INSERT INTO shift_handovers (code, plant_code, shift_on, shift_name,"
            " outgoing, incoming, summary, open_issues, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)",
            (
                code,
                plant["code"],
                day.isoformat(),
                shift_name,
                outgoing,
                incoming.strip(),
                summary.strip(),
                open_issues.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "shift_handover", code, f"{plant['code']} {shift_name}")
    return get_handover(store, code)


def get_handover(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("shift_handovers", "shift handover", code)
    row["snapshot"] = _snapshot(store, str(row["plant_code"]))
    return row


def list_handovers(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.require_choice(status, specs.HANDOVER_STATUSES, "status") if status else None
    return store.query_all(
        "SELECT * FROM shift_handovers"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY shift_on DESC, code",
        (plant, plant, checked, checked),
    )


def acknowledge_handover(
    store: Store, actor: str | None, code: str, incoming: str = ""
) -> dict[str, Any]:
    actor = require_actor(actor)
    with store.transaction():
        handover = get_handover(store, code)
        if handover["status"] != "open":
            raise invalid("status", "handover is already acknowledged")
        store.execute(
            "UPDATE shift_handovers SET status = 'acknowledged',"
            " acknowledged_at = ?, incoming = CASE WHEN ? != '' THEN ? ELSE incoming END"
            " WHERE code = ?",
            (
                specs.format_datetime(specs.now_utc()),
                incoming.strip(),
                incoming.strip(),
                handover["code"],
            ),
        )
        store.audit(actor, "acknowledge", "shift_handover", str(handover["code"]))
    return get_handover(store, code)


def handover_digest(store: Store, plant_code: str | None = None) -> dict[str, Any]:
    """Unacknowledged handovers and the latest note per plant."""
    plant = specs.optional_code(plant_code, "plant")
    open_rows = list_handovers(store, plant, status="open")
    latest = store.query_all(
        "SELECT h.* FROM shift_handovers h"
        " WHERE (? IS NULL OR h.plant_code = ?)"
        " AND h.code = (SELECT code FROM shift_handovers"
        "   WHERE plant_code = h.plant_code ORDER BY shift_on DESC, code DESC LIMIT 1)"
        " ORDER BY h.plant_code",
        (plant, plant),
    )
    return {
        "plant_code": plant,
        "unacknowledged": len(open_rows),
        "open_handovers": open_rows,
        "latest_by_plant": latest,
    }
