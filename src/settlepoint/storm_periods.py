"""Storm return periods: opening, reading and listing returns.

A period is the return that is actually submitted: one plant, one
calendar month or year, frozen catchment snapshots and a checklist
behind it. Free-form windows would let a return quietly skip a bad
week, so the kind pins the window to the calendar it names, and a
replacement period keeps the plant, kind and window of the
superseded return it replaces. Targets, monitor days and catchment
measurement live in ``storm_compliance``; freezing, sign-off and
submission live in ``storm_compliance_workflow``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import entities, ranking, specs, storm_compliance
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PERIOD_KINDS = ("monthly", "annual")
PERIOD_STATUSES = ("draft", "prepared", "signed_off", "submitted", "superseded")
PERIOD_REGISTRY = entities.Registry(
    "storm_return_periods", "storm return period", "storm_return_period"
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
        name: sum(1 for s in snapshots if s["classification"] == name)
        for name in storm_compliance.CLASSIFICATIONS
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
            or any(
                float(snap["completeness_pct"]) < storm_compliance.COMPLETENESS_FLOOR_PCT
                for snap in snapshots
            )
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
