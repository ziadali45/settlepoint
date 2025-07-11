"""Storm overflow compliance returns: targets, periods, snapshots.

``spill_compliance`` answers a live question over overflow events;
this module owns the return that is actually submitted. A target
states, per catchment and effective period, the spill count,
duration and dry-weather spill count a return is judged against.
Freezing a return period snapshots every catchment of the plant
exactly as measured then, so later event edits cannot move a
prepared or submitted return. Monitor days carry the rainfall and
event-duration uptime behind each snapshot: a completeness score
below the stated floor makes the snapshot partial, never silently
complete. Checklist, sign-off and dry-spill investigations live in
``storm_compliance_workflow``; cross-catchment reporting in
``storm_compliance_reports``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import entities, ranking, specs, spill_compliance
from settlepoint.errors import conflict, invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PERIOD_KINDS = ("monthly", "annual")
PERIOD_STATUSES = ("draft", "prepared", "signed_off", "submitted", "superseded")
CLASSIFICATIONS = ("compliant", "at_risk", "breach", "unclassified")
GAUGE_STATUSES = ("ok", "degraded", "offline")
# A return whose monitors covered less than this share of the period
# is reported partial: the missing days could hide spills.
COMPLETENESS_FLOOR_PCT = 90.0
# Within this share of a target ceiling a catchment is at risk even
# though it has not breached yet.
AT_RISK_SHARE = 0.8
TARGET_REGISTRY = entities.Registry("storm_targets", "storm target", "storm_target")
PERIOD_REGISTRY = entities.Registry(
    "storm_return_periods", "storm return period", "storm_return_period"
)


def classify(spills: int, duration_hours: float, dry_spills: int, target: Row | None) -> str:
    """Judge measured spills against one target row, or none.

    Breach is any measure over its ceiling; at risk is any measure
    at or beyond the stated share of a positive ceiling, so a
    catchment exactly on its ceiling is at risk, not compliant.
    Without a target in force the honest answer is unclassified.
    """
    if target is None:
        return "unclassified"
    measured = (
        (float(spills), float(target["max_spills"])),
        (float(duration_hours), float(target["max_duration_hours"])),
        (float(dry_spills), float(target["max_dry_spills"])),
    )
    if any(value > ceiling for value, ceiling in measured):
        return "breach"
    if any(ceiling > 0 and value >= AT_RISK_SHARE * ceiling for value, ceiling in measured):
        return "at_risk"
    return "compliant"


def catchment_stats(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Measured spills, rainfall and coverage for one catchment window.

    Durations sum closed events only; an event with no end time is
    counted as missing duration and flags the window partial rather
    than contributing a guessed duration. Completeness is the
    uptime-weighted monitor days over the calendar days expected.
    """
    catchment = get_catchment(store, catchment_code)
    start, end = specs.require_date_range(since, until)
    expected = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    dry_causes = spill_compliance.DRY_WEATHER_CAUSES
    spills = store.query_one_required(
        "SELECT COUNT(*) AS spills,"
        " SUM(CASE WHEN cause IN (?, ?, ?, ?) THEN 1 ELSE 0 END) AS dry_spills,"
        " SUM(CASE WHEN status <> 'closed' THEN 1 ELSE 0 END) AS open_spills,"
        " SUM(CASE WHEN ended_at IS NULL THEN 1 ELSE 0 END) AS missing_duration,"
        " COALESCE(SUM(CASE WHEN ended_at IS NOT NULL THEN"
        "   (julianday(ended_at) - julianday(started_at)) * 24.0 END), 0)"
        "   AS duration_hours,"
        " COALESCE(MAX(CASE WHEN ended_at IS NOT NULL THEN"
        "   (julianday(ended_at) - julianday(started_at)) * 24.0 END), 0)"
        "   AS longest_hours,"
        " COALESCE(SUM(estimated_volume_m3), 0) AS volume_m3"
        " FROM overflow_events WHERE catchment_code = ?"
        " AND date(started_at) BETWEEN ? AND ?",
        (*dry_causes, catchment["code"], start, end),
    )
    monitor = store.query_one_required(
        "SELECT COUNT(*) AS monitor_days,"
        " COALESCE(SUM(rainfall_mm), 0) AS rainfall_mm,"
        " COALESCE(SUM(monitor_uptime_pct), 0) AS uptime_sum,"
        " SUM(CASE WHEN gauge_status <> 'ok' THEN 1 ELSE 0 END) AS degraded_days"
        " FROM storm_monitor_days WHERE catchment_code = ?"
        " AND read_on BETWEEN ? AND ?",
        (catchment["code"], start, end),
    )
    rainfall = round(float(monitor["rainfall_mm"]), 3)
    completeness = min(100.0, float(monitor["uptime_sum"]) / expected)
    count = int(spills["spills"])
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "since": start,
        "until": end,
        "expected_days": expected,
        "spills": count,
        "dry_spills": int(spills["dry_spills"] or 0),
        "open_spills": int(spills["open_spills"] or 0),
        "missing_duration": int(spills["missing_duration"] or 0),
        "total_duration_hours": round(float(spills["duration_hours"]), 3),
        "longest_duration_hours": round(float(spills["longest_hours"]), 3),
        "volume_m3": round(float(spills["volume_m3"]), 3),
        "rainfall_mm": rainfall,
        "monitor_days": int(monitor["monitor_days"]),
        "degraded_days": int(monitor["degraded_days"] or 0),
        "completeness_pct": round(completeness, 2),
        "spills_per_100mm": round(100.0 * count / rainfall, 4) if rainfall > 0 else None,
        "duration_per_100mm": (
            round(100.0 * float(spills["duration_hours"]) / rainfall, 4) if rainfall > 0 else None
        ),
        "dry_share_pct": ranking.pct(int(spills["dry_spills"] or 0), count),
        "partial": (
            int(spills["missing_duration"] or 0) > 0 or completeness < COMPLETENESS_FLOOR_PCT
        ),
    }


def create_target(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    effective_from: str,
    max_spills: int,
    max_duration_hours: float,
    *,
    effective_to: str | None = None,
    max_dry_spills: int = 0,
) -> Row:
    """State one catchment target; overlapping targets are refused.

    Two targets covering the same day would leave classification
    ambiguous, so the overlap check runs inside the transaction
    against every existing target of the catchment.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    start = specs.parse_date(effective_from, "effective_from")
    end = specs.parse_date(effective_to, "effective_to") if effective_to else None
    if end is not None and end < start:
        raise invalid("effective_to", "must not precede effective_from")
    values = {
        "effective_from": start.isoformat(),
        "effective_to": end.isoformat() if end else None,
        "max_spills": specs.require_whole(max_spills, "max_spills", 0, 100000),
        "max_duration_hours": specs.require_non_negative(max_duration_hours, "max_duration_hours"),
        "max_dry_spills": specs.require_whole(max_dry_spills, "max_dry_spills", 0, 100000),
    }

    def no_overlap(catchment: Row) -> None:
        clash = store.query_one(
            "SELECT code FROM storm_targets WHERE catchment_code = ?"
            " AND effective_from <= COALESCE(?, '9999-12-31')"
            " AND COALESCE(effective_to, '9999-12-31') >= ?",
            (catchment["code"], values["effective_to"], values["effective_from"]),
        )
        if clash is not None:
            raise conflict(f"target overlaps {clash['code']} for this catchment")

    return entities.create_child_entity(
        store,
        actor,
        TARGET_REGISTRY,
        code,
        get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_target,
        audit_prefix="catchment",
        check=no_overlap,
    )


def get_target(store: Store, code: str) -> Row:
    row = store.fetch_code("storm_targets", "storm target", code)
    catchment = get_catchment(store, str(row["catchment_code"]))
    return {**row, "plant_code": catchment["plant_code"]}


def list_targets(
    store: Store, catchment_code: str | None = None, plant_code: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT t.code FROM storm_targets t"
        " JOIN catchments c ON c.code = t.catchment_code"
        " WHERE (? IS NULL OR t.catchment_code = ?)"
        " AND (? IS NULL OR c.plant_code = ?)"
        " ORDER BY t.catchment_code, t.effective_from, t.code",
        (catchment, catchment, plant, plant),
    )
    return [get_target(store, str(row["code"])) for row in rows]


def target_in_force(store: Store, catchment_code: str, on_date: str) -> Row | None:
    """The target covering one date, or ``None`` when none was stated."""
    day = specs.parse_date(on_date, "on_date").isoformat()
    row = store.query_one(
        "SELECT code FROM storm_targets WHERE catchment_code = ?"
        " AND effective_from <= ?"
        " AND (effective_to IS NULL OR effective_to >= ?)"
        " ORDER BY effective_from DESC LIMIT 1",
        (catchment_code, day, day),
    )
    return get_target(store, str(row["code"])) if row else None


def record_monitor_day(
    store: Store,
    actor: str | None,
    catchment_code: str,
    read_on: str,
    rainfall_mm: float,
    monitor_uptime_pct: float,
    *,
    gauge_status: str = "ok",
) -> Row:
    """Record (or correct) one catchment monitor day, audited.

    Gauge status and uptime must agree: an offline gauge cannot
    claim uptime, and a healthy gauge below the completeness floor
    is degraded by definition, so both are refused rather than
    stored as a contradiction a return would inherit.
    """
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    rainfall = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    uptime = specs.require_non_negative(monitor_uptime_pct, "monitor_uptime_pct")
    if uptime > 100.0:
        raise invalid("monitor_uptime_pct", "must not exceed 100")
    status = specs.require_choice(gauge_status, GAUGE_STATUSES, "gauge_status")
    if status == "offline" and uptime > 0:
        raise invalid("monitor_uptime_pct", "an offline gauge has zero uptime")
    if status == "ok" and uptime < COMPLETENESS_FLOOR_PCT:
        raise invalid("gauge_status", "uptime below 90 percent is degraded, not ok")
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO storm_monitor_days (catchment_code, read_on, rainfall_mm,"
            " monitor_uptime_pct, gauge_status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (catchment_code, read_on) DO UPDATE SET"
            " rainfall_mm = excluded.rainfall_mm,"
            " monitor_uptime_pct = excluded.monitor_uptime_pct,"
            " gauge_status = excluded.gauge_status,"
            " updated_at = excluded.updated_at",
            (catchment["code"], day, rainfall, uptime, status, now, now),
        )
        store.audit(actor, "monitor_day", "catchment", str(catchment["code"]), day)
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "read_on": day,
        "rainfall_mm": rainfall,
        "monitor_uptime_pct": uptime,
        "gauge_status": status,
        "partial": uptime < COMPLETENESS_FLOOR_PCT,
    }


def list_monitor_days(
    store: Store,
    catchment_code: str | None = None,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT m.catchment_code, c.plant_code, m.read_on, m.rainfall_mm,"
        " m.monitor_uptime_pct, m.gauge_status"
        " FROM storm_monitor_days m"
        " JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR m.catchment_code = ?)"
        " AND (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR m.read_on >= ?) AND (? IS NULL OR m.read_on <= ?)"
        " ORDER BY m.read_on, m.catchment_code",
        (catchment, catchment, plant, plant, *specs.optional_date_range(since, until)),
    )


def _validate_period_dates(kind: str, start: date, end: date) -> None:
    """A monthly return covers one calendar month, annual one year.

    Free-form windows would let a return quietly skip a bad week;
    the kind therefore pins the window to the calendar it names.
    """
    if kind == "monthly":
        first = start.replace(day=1)
        next_month = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        last = date.fromordinal(next_month.toordinal() - 1)
        if start != first or end != last:
            raise invalid("period_start", "a monthly return covers one calendar month")
    elif start != date(start.year, 1, 1) or end != date(start.year, 12, 31):
        raise invalid("period_start", "an annual return covers one calendar year")


def create_period(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    kind: str,
    period_start: str,
    period_end: str,
    due_on: str,
    *,
    note: str = "",
    supersedes: str | None = None,
) -> Row:
    """Open a draft return period, optionally replacing a superseded one."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    period_kind = specs.require_choice(kind, PERIOD_KINDS, "kind")
    start = specs.parse_date(period_start, "period_start")
    end = specs.parse_date(period_end, "period_end")
    due = specs.parse_date(due_on, "due_on")
    if end < start:
        raise invalid("period_end", "must not precede period_start")
    _validate_period_dates(period_kind, start, end)
    if due < end:
        raise invalid("due_on", "must not precede period_end")
    note_text = specs.optional_text(note, "note")
    now = specs.format_datetime(specs.now_utc())

    def check(plant: Row) -> None:
        clash = store.query_one(
            "SELECT code FROM storm_return_periods WHERE plant_code = ?"
            " AND kind = ? AND period_start = ? AND period_end = ?"
            " AND status <> 'superseded'",
            (plant["code"], period_kind, start.isoformat(), end.isoformat()),
        )
        if clash is not None:
            raise conflict(f"return period already exists as {clash['code']}")
        if supersedes:
            old = store.fetch_code("storm_return_periods", "storm return period", supersedes)
            if old["status"] != "superseded":
                raise conflict(f"period {old['code']} is {old['status']}, not superseded")
            if old["plant_code"] != plant["code"] or old["kind"] != period_kind:
                raise conflict("a replacement return keeps the plant and kind it replaces")
            if old["period_start"] != start.isoformat():
                raise conflict("a replacement return covers the same period it replaces")

    period = entities.create_plant_entity(
        store,
        actor,
        PERIOD_REGISTRY,
        code,
        plant_code,
        {
            "kind": period_kind,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "due_on": due.isoformat(),
            "status": "draft",
            "note": note_text,
            "updated_at": now,
        },
        get_period,
        check=check,
    )
    if supersedes:
        with store.transaction():
            store.execute(
                "UPDATE storm_return_periods SET superseded_by = ?, updated_at = ? WHERE code = ?",
                (code, now, supersedes),
            )
            store.audit(actor, "superseded_by", "storm_return_period", supersedes, code)
        period = get_period(store, code)
    return period


def get_period(store: Store, code: str) -> Row:
    row = store.fetch_code("storm_return_periods", "storm return period", code)
    snapshots = store.query_all(
        "SELECT * FROM storm_return_snapshots WHERE period_code = ? ORDER BY catchment_code",
        (row["code"],),
    )
    checks = store.query_all(
        "SELECT check_key, status, checked_by, checked_on, note"
        " FROM storm_return_checks WHERE period_code = ? ORDER BY check_key",
        (row["code"],),
    )
    classifications = {
        name: sum(1 for s in snapshots if s["classification"] == name) for name in CLASSIFICATIONS
    }
    submitted = row["submitted_on"]
    return {
        **row,
        "snapshots": snapshots,
        "checks": checks,
        "catchments": len(snapshots),
        "total_spills": sum(int(snap["spills"]) for snap in snapshots),
        "total_dry_spills": sum(int(snap["dry_spills"]) for snap in snapshots),
        "total_volume_m3": round(sum(float(snap["volume_m3"]) for snap in snapshots), 3),
        "classifications": classifications,
        "mean_completeness_pct": ranking.mean(
            [float(snap["completeness_pct"]) for snap in snapshots], digits=2
        ),
        "submitted_late": bool(submitted and str(submitted) > str(row["due_on"])),
        "partial": (
            not snapshots
            or classifications["unclassified"] > 0
            or any(float(snap["completeness_pct"]) < COMPLETENESS_FLOOR_PCT for snap in snapshots)
            or any(int(snap["missing_duration"]) > 0 for snap in snapshots)
        ),
    }


def list_periods(
    store: Store, plant_code: str | None = None, status: str | None = None, kind: str | None = None
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, PERIOD_STATUSES, "status")
    period_kind = specs.optional_choice(kind, PERIOD_KINDS, "kind")
    rows = store.query_all(
        "SELECT code FROM storm_return_periods"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " AND (? IS NULL OR kind = ?)"
        " ORDER BY period_start DESC, plant_code, code",
        (plant, plant, wanted, wanted, period_kind, period_kind),
    )
    return [get_period(store, str(row["code"])) for row in rows]
