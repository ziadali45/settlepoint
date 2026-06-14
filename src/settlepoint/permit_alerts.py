"""Threshold forecast alerts: listing, status handling, burden.

A forecast run that crosses its term's alert fraction raises an
alert; this module owns what happens to it afterwards. Alerts move
open to acknowledged to resolved, never backwards, and every move
stamps who acted and when. The summary states the open burden by
level and status with the oldest open alert first, so a stale
warning cannot hide behind newer ones.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ALERT_LEVELS = ("watch", "warning", "critical")
ALERT_STATUSES = ("open", "acknowledged", "resolved")
ALERT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("acknowledged", "resolved"),
    "acknowledged": ("resolved",),
    "resolved": (),
}


def list_alerts(
    store: Store, term_code: str | None = None, status: str | None = None, level: str | None = None
) -> list[Row]:
    term = specs.optional_code(term_code, "term")
    state = specs.optional_choice(status, ALERT_STATUSES, "status")
    severity = specs.optional_choice(level, ALERT_LEVELS, "level")
    return store.query_all(
        "SELECT a.*, t.permit_code, t.parameter, t.limit_value, t.unit"
        " FROM permit_forecast_alerts a"
        " JOIN permit_limit_terms t ON t.code = a.term_code"
        " WHERE (? IS NULL OR a.term_code = ?) AND (? IS NULL OR a.status = ?)"
        " AND (? IS NULL OR a.level = ?)"
        " ORDER BY a.raised_on, a.code",
        (term, term, state, state, severity, severity),
    )


def set_alert_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    on_date: str | None = None,
    alert_note: str = "",
) -> Row:
    """Acknowledge or resolve an alert, stamping who and when."""
    actor = require_actor(actor)
    status = specs.require_choice(status, ALERT_STATUSES, "status")
    day = specs.as_of_day(on_date)
    with store.transaction():
        alert = store.fetch_code("permit_forecast_alerts", "permit forecast alert", code)
        specs.require_transition(
            "permit forecast alert", ALERT_TRANSITIONS, str(alert["status"]), status
        )
        if status == "acknowledged":
            store.execute(
                "UPDATE permit_forecast_alerts SET status = ?, acknowledged_by = ?,"
                " acknowledged_on = ?, note = ? WHERE code = ?",
                (status, actor, day.isoformat(), specs.optional_text(alert_note, "note"), code),
            )
        else:
            store.execute(
                "UPDATE permit_forecast_alerts SET status = ?, resolved_on = ?,"
                " note = ? WHERE code = ?",
                (status, day.isoformat(), specs.optional_text(alert_note, "note"), code),
            )
        store.audit(actor, "status", "permit_forecast_alert", code, f"{alert['status']}->{status}")
    return store.fetch_code("permit_forecast_alerts", "permit forecast alert", code)


def alert_summary(store: Store, plant_code: str | None = None) -> Row:
    """Open alert burden by level and status, oldest open alert first."""
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT a.level, a.status, a.raised_on, a.code FROM permit_forecast_alerts a"
        " JOIN permit_limit_terms t ON t.code = a.term_code"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " ORDER BY a.raised_on, a.code",
        (plant, plant),
    )
    by_level = dict.fromkeys(ALERT_LEVELS, 0)
    by_status = dict.fromkeys(ALERT_STATUSES, 0)
    oldest_open: Row | None = None
    for row in rows:
        by_level[str(row["level"])] += 1
        by_status[str(row["status"])] += 1
        if row["status"] == "open" and oldest_open is None:
            oldest_open = {"code": row["code"], "raised_on": row["raised_on"]}
    return {
        "plant_code": plant,
        "alerts": len(rows),
        "open": by_status["open"],
        "by_level": by_level,
        "by_status": by_status,
        "oldest_open": oldest_open,
        "partial": not rows,
    }
