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
