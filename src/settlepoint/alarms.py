"""Alarm management: raise, acknowledge, shelve, clear, escalate.

An alarm is a stateful obligation, not a log line: it stays active
until someone acknowledges it and stays open until cleared, with
shelving as a time-boxed suppression that expires on its own. Every
transition is timestamped so response performance (time to
acknowledge, time to clear) is measurable, and unacknowledged
high/critical alarms escalate on age. Repeat sources are surfaced
because an alarm that fires weekly is a maintenance problem wearing
an alarm's clothes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from settlepoint import assets, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

# Minutes an alarm may sit unacknowledged before it escalates.
ESCALATION_MINUTES: dict[str, int] = {"critical": 15, "high": 60, "medium": 240, "low": 1440}


def _parse_moment(value: str | None, field: str) -> datetime:
    if value is None:
        return specs.now_utc()
    return specs.parse_datetime(value, field)


def raise_alarm(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    source: str,
    *,
    severity: str = "medium",
    message: str = "",
    asset_code: str | None = None,
    raised_at: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    source = specs.require_text(source, "source")
    severity = specs.require_choice(severity, specs.ALARM_SEVERITIES, "severity")
    raised = _parse_moment(raised_at, "raised_at")
    with store.transaction():
        plant = get_plant(store, plant_code)
        asset = assets.get_asset(store, asset_code) if asset_code else None
        if store.exists("alarms", code):
            raise duplicate("alarm", code)
        store.execute(
            "INSERT INTO alarms (code, plant_code, asset_code, severity, source,"
            " message, status, raised_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                code,
                plant["code"],
                asset["code"] if asset else None,
                severity,
                source,
                message.strip(),
                specs.format_datetime(raised),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "raise", "alarm", code, f"{severity} {source}")
    return get_alarm(store, code)


def get_alarm(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("alarms", "alarm", code)
    row["escalation_minutes"] = ESCALATION_MINUTES[str(row["severity"])]
    return row


# The only UPDATE fragments _transition may interpolate; values are
# always bound parameters.
_ALLOWED_ASSIGNMENTS = frozenset(
    {
        "status = 'acknowledged', acknowledged_at = ?, acknowledged_by = ?, shelved_until = NULL",
        "status = 'shelved', shelved_until = ?",
        "status = 'cleared', cleared_at = ?, cleared_by = ?, shelved_until = NULL",
    }
)


def _transition(
    store: Store,
    actor: str,
    code: str,
    action: str,
    allowed: tuple[str, ...],
    assignments: str,
    values: tuple[Any, ...],
    detail: str = "",
) -> dict[str, Any]:
    """Apply one lifecycle transition with its guard and audit row."""
    if assignments not in _ALLOWED_ASSIGNMENTS:
        raise invalid("assignments", "unknown alarm transition")
    with store.transaction():
        alarm = get_alarm(store, code)
        if alarm["status"] not in allowed:
            raise invalid("status", f"cannot {action} a {alarm['status']} alarm")
        store.execute(f"UPDATE alarms SET {assignments} WHERE code = ?", (*values, alarm["code"]))
        store.audit(actor, action, "alarm", str(alarm["code"]), detail)
    return get_alarm(store, code)


def _require_not_before_raise(alarm: dict[str, Any], moment: datetime, field: str) -> None:
    if moment < specs.parse_datetime(str(alarm["raised_at"]), "raised_at"):
        raise invalid(field, "must not precede raised_at")


def acknowledge_alarm(
    store: Store, actor: str | None, code: str, at: str | None = None
) -> dict[str, Any]:
    actor = require_actor(actor)
    moment = _parse_moment(at, "acknowledged_at")
    _require_not_before_raise(get_alarm(store, code), moment, "acknowledged_at")
    return _transition(
        store,
        actor,
        code,
        "acknowledge",
        ("active", "shelved"),
        "status = 'acknowledged', acknowledged_at = ?, acknowledged_by = ?, shelved_until = NULL",
        (specs.format_datetime(moment), actor),
    )


def shelve_alarm(
    store: Store, actor: str | None, code: str, hours: float, at: str | None = None
) -> dict[str, Any]:
    actor = require_actor(actor)
    span = specs.require_positive(hours, "hours")
    if span > 24 * 30:
        raise invalid("hours", "shelving is capped at 30 days")
    moment = _parse_moment(at, "shelved_at")
    until = moment + timedelta(hours=span)
    return _transition(
        store,
        actor,
        code,
        "shelve",
        ("active", "acknowledged", "shelved"),
        "status = 'shelved', shelved_until = ?",
        (specs.format_datetime(until),),
        f"until={until.isoformat()}",
    )


def clear_alarm(
    store: Store, actor: str | None, code: str, at: str | None = None
) -> dict[str, Any]:
    actor = require_actor(actor)
    moment = _parse_moment(at, "cleared_at")
    _require_not_before_raise(get_alarm(store, code), moment, "cleared_at")
    return _transition(
        store,
        actor,
        code,
        "clear",
        ("active", "acknowledged", "shelved"),
        "status = 'cleared', cleared_at = ?, cleared_by = ?, shelved_until = NULL",
        (specs.format_datetime(moment), actor),
    )


def list_alarms(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    severity: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    checked_status = (
        specs.require_choice(status, specs.ALARM_STATUSES, "status") if status else None
    )
    checked_severity = (
        specs.require_choice(severity, specs.ALARM_SEVERITIES, "severity") if severity else None
    )
    return store.query_all(
        "SELECT * FROM alarms"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?)"
        " AND (? IS NULL OR severity = ?)"
        " ORDER BY raised_at, code",
        (plant, plant, checked_status, checked_status, checked_severity, checked_severity),
    )


def alarm_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Open alarms, escalations due, response times, repeat sources."""
    plant = specs.optional_code(plant_code, "plant")
    moment = _parse_moment(as_of, "as_of")
    rows = store.query_all(
        "SELECT * FROM alarms WHERE (? IS NULL OR plant_code = ?) ORDER BY raised_at",
        (plant, plant),
    )
    open_rows = [row for row in rows if row["status"] != "cleared"]
    escalated = []
    for row in open_rows:
        if row["status"] != "active":
            continue
        raised = specs.parse_datetime(str(row["raised_at"]), "raised_at")
        age_minutes = (moment - raised).total_seconds() / 60.0
        limit = ESCALATION_MINUTES[str(row["severity"])]
        if age_minutes > limit:
            escalated.append(
                {
                    "code": row["code"],
                    "severity": row["severity"],
                    "source": row["source"],
                    "age_minutes": round(age_minutes, 1),
                    "escalation_minutes": limit,
                }
            )
    ack_minutes = [
        (
            specs.parse_datetime(str(row["acknowledged_at"]), "acknowledged_at")
            - specs.parse_datetime(str(row["raised_at"]), "raised_at")
        ).total_seconds()
        / 60.0
        for row in rows
        if row["acknowledged_at"]
    ]
    clear_minutes = [
        (
            specs.parse_datetime(str(row["cleared_at"]), "cleared_at")
            - specs.parse_datetime(str(row["raised_at"]), "raised_at")
        ).total_seconds()
        / 60.0
        for row in rows
        if row["cleared_at"]
    ]
    by_source: dict[str, int] = {}
    for row in rows:
        by_source[str(row["source"])] = by_source.get(str(row["source"]), 0) + 1
    repeat_sources = [
        {"source": source, "alarms": count}
        for source, count in sorted(by_source.items(), key=lambda item: -item[1])
        if count >= 3
    ]
    return {
        "plant_code": plant,
        "as_of": specs.format_datetime(moment),
        "alarms": len(rows),
        "open": len(open_rows),
        "active_unacknowledged": sum(1 for row in rows if row["status"] == "active"),
        "shelved": sum(1 for row in rows if row["status"] == "shelved"),
        "escalated": escalated,
        "mean_ack_minutes": round(sum(ack_minutes) / len(ack_minutes), 2) if ack_minutes else None,
        "mean_clear_minutes": round(sum(clear_minutes) / len(clear_minutes), 2)
        if clear_minutes
        else None,
        "repeat_sources": repeat_sources,
    }
