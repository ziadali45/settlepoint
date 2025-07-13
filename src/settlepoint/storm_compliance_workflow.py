"""Return preparation workflow: freeze, checklist, sign-off, submit.

Freezing snapshots every catchment against the target in force at
the period end and seeds the checklist pending. Sign-off is
segregated from preparation and refused while any check is pending
or failed; a submitted return is corrected by superseding it.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs, storm_compliance
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
CHECK_KEYS = (
    "events_reconciled",
    "durations_complete",
    "dry_spills_investigated",
    "monitor_coverage_reviewed",
    "targets_applied",
)
CHECK_STATUSES = ("pending", "pass", "fail", "waived")


def freeze_period(store: Store, actor: str | None, code: str) -> Row:
    """Snapshot every catchment of the plant and seed the checklist.

    Refreezing a prepared return is refused: the checklist may
    already attest to the frozen numbers, so a new freeze would
    silently invalidate that attestation. Supersede instead.
    """
    actor = require_actor(actor)
    with store.transaction():
        period = storm_compliance.get_period(store, code)
        if period["status"] != "draft":
            raise conflict(f"return period is {period['status']}; only a draft can freeze")
        catchments = store.query_all(
            "SELECT code FROM catchments WHERE plant_code = ?"
            " AND status <> 'decommissioned' ORDER BY code",
            (period["plant_code"],),
        )
        if not catchments:
            raise conflict("plant has no catchments to return")
        now = specs.format_datetime(specs.now_utc())
        store.execute("DELETE FROM storm_return_snapshots WHERE period_code = ?", (period["code"],))
        for catchment in catchments:
            stats = storm_compliance.catchment_stats(
                store,
                str(catchment["code"]),
                str(period["period_start"]),
                str(period["period_end"]),
            )
            target = storm_compliance.target_in_force(
                store, str(catchment["code"]), str(period["period_end"])
            )
            verdict = storm_compliance.classify(
                int(stats["spills"]),
                float(stats["total_duration_hours"]),
                int(stats["dry_spills"]),
                target,
            )
            store.execute(
                "INSERT INTO storm_return_snapshots (period_code, catchment_code,"
                " target_code, spills, dry_spills, open_spills, missing_duration,"
                " total_duration_hours, longest_duration_hours, volume_m3,"
                " rainfall_mm, monitor_days, expected_days, completeness_pct,"
                " classification, frozen_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    period["code"],
                    catchment["code"],
                    target["code"] if target else None,
                    stats["spills"],
                    stats["dry_spills"],
                    stats["open_spills"],
                    stats["missing_duration"],
                    stats["total_duration_hours"],
                    stats["longest_duration_hours"],
                    stats["volume_m3"],
                    stats["rainfall_mm"],
                    stats["monitor_days"],
                    stats["expected_days"],
                    stats["completeness_pct"],
                    verdict,
                    now,
                ),
            )
        for key in CHECK_KEYS:
            store.execute(
                "INSERT INTO storm_return_checks (period_code, check_key, status,"
                " created_at, updated_at) VALUES (?, ?, 'pending', ?, ?)"
                " ON CONFLICT (period_code, check_key) DO UPDATE SET"
                " status = 'pending', checked_by = '', checked_on = NULL,"
                " note = '', updated_at = excluded.updated_at",
                (period["code"], key, now, now),
            )
        store.execute(
            "UPDATE storm_return_periods SET status = 'prepared', prepared_by = ?,"
            " updated_at = ? WHERE code = ?",
            (actor, now, period["code"]),
        )
        store.audit(
            actor, "freeze", "storm_return_period", str(period["code"]), str(len(catchments))
        )
    return storm_compliance.get_period(store, code)


def set_check(
    store: Store,
    actor: str | None,
    code: str,
    check_key: str,
    status: str,
    *,
    checked_on: str | None = None,
    note: str = "",
) -> Row:
    """Record one preparation check against a prepared return."""
    actor = require_actor(actor)
    key = specs.require_choice(check_key, CHECK_KEYS, "check_key")
    wanted = specs.require_choice(status, CHECK_STATUSES, "status")
    day = specs.parse_date(checked_on, "checked_on") if checked_on else None
    note_text = specs.optional_text(note, "note")
    if wanted == "waived" and not note_text:
        raise invalid("note", "a waived check must state its reason")
    with store.transaction():
        period = storm_compliance.get_period(store, code)
        if period["status"] != "prepared":
            raise conflict(f"return period is {period['status']}; checks need a prepared return")
        if day is not None and day.isoformat() < str(period["period_end"]):
            raise invalid("checked_on", "must not precede the period end")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "UPDATE storm_return_checks SET status = ?, checked_by = ?,"
            " checked_on = ?, note = ?, updated_at = ?"
            " WHERE period_code = ? AND check_key = ?",
            (
                wanted,
                actor if wanted != "pending" else "",
                day.isoformat() if day and wanted != "pending" else None,
                note_text,
                now,
                period["code"],
                key,
            ),
        )
        store.audit(actor, "check", "storm_return_period", str(period["code"]), f"{key}={wanted}")
    return storm_compliance.get_period(store, code)


def sign_off_period(
    store: Store, actor: str | None, code: str, *, signed_off_on: str | None = None
) -> Row:
    """Sign off a prepared return; the preparer cannot sign their own.

    Every checklist item must pass or be waived with its reason.
    A breach classification does not block sign-off: the return
    reports performance honestly, it does not require it to be good.
    """
    actor = require_actor(actor)
    day = specs.parse_date(signed_off_on, "signed_off_on") if signed_off_on else None
    with store.transaction():
        period = storm_compliance.get_period(store, code)
        if period["status"] != "prepared":
            raise conflict(f"return period is {period['status']}; only a prepared return signs off")
        if actor == period["prepared_by"]:
            raise conflict("the preparer cannot sign off their own return")
        unresolved = [
            str(check["check_key"])
            for check in period["checks"]
            if check["status"] in ("pending", "fail")
        ]
        if unresolved:
            raise conflict(f"unresolved checks: {', '.join(unresolved)}")
        if day is not None and day.isoformat() < str(period["period_end"]):
            raise invalid("signed_off_on", "must not precede the period end")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "UPDATE storm_return_periods SET status = 'signed_off', signed_off_by = ?,"
            " signed_off_on = ?, updated_at = ? WHERE code = ?",
            (actor, day.isoformat() if day else now[:10], now, period["code"]),
        )
        store.audit(actor, "sign_off", "storm_return_period", str(period["code"]), actor)
    return storm_compliance.get_period(store, code)


def submit_period(
    store: Store, actor: str | None, code: str, *, submitted_on: str | None = None
) -> Row:
    """Submit a signed-off return; lateness is reported, not hidden."""
    actor = require_actor(actor)
    day = specs.parse_date(submitted_on, "submitted_on") if submitted_on else None
    with store.transaction():
        period = storm_compliance.get_period(store, code)
        if period["status"] != "signed_off":
            raise conflict(f"return period is {period['status']}; only a signed-off return submits")
        if day is not None and day.isoformat() < str(period["signed_off_on"]):
            raise invalid("submitted_on", "must not precede sign-off")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "UPDATE storm_return_periods SET status = 'submitted', submitted_on = ?,"
            " updated_at = ? WHERE code = ?",
            (day.isoformat() if day else now[:10], now, period["code"]),
        )
        store.audit(
            actor, "submit", "storm_return_period", str(period["code"]), str(period["due_on"])
        )
    return storm_compliance.get_period(store, code)


def supersede_period(store: Store, actor: str | None, code: str, *, note: str = "") -> Row:
    """Withdraw a return so a replacement can cover the same period.

    A submitted return may be superseded (the correction path), but
    its snapshots stay frozen for audit; nothing is deleted.
    """
    actor = require_actor(actor)
    note_text = specs.optional_text(note, "note")
    with store.transaction():
        period = storm_compliance.get_period(store, code)
        if period["status"] == "superseded":
            raise conflict("return period is already superseded")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "UPDATE storm_return_periods SET status = 'superseded',"
            " note = CASE WHEN ? <> '' THEN ? ELSE note END, updated_at = ?"
            " WHERE code = ?",
            (note_text, note_text, now, period["code"]),
        )
        store.audit(actor, "supersede", "storm_return_period", str(period["code"]), note_text)
    return storm_compliance.get_period(store, code)
