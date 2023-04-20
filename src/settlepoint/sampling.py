"""Sampling schedules and sample chain-of-custody.

A schedule says a parameter at a point must be sampled every N days;
completing it against a real sample advances the due date from the
sampling day, so late sampling does not silently compress the next
interval. Custody events record every hand-off of a sample bottle,
with its seal and condition, so a result can be traced to the sampler.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.compliance import get_sample
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def create_schedule(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    point: str,
    parameter: str,
    frequency_days: int,
    starts_on: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    if isinstance(frequency_days, bool) or not isinstance(frequency_days, int):
        raise invalid("frequency_days", "must be a whole number of days")
    if frequency_days < 1 or frequency_days > 366:
        raise invalid("frequency_days", "must be between 1 and 366")
    starts = specs.parse_date(starts_on, "starts_on")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("sampling_schedules", code):
            raise duplicate("sampling schedule", code)
        store.execute(
            "INSERT INTO sampling_schedules (code, plant_code, point, parameter,"
            " frequency_days, starts_on, next_due_on, active, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (
                code,
                plant["code"],
                point,
                parameter,
                frequency_days,
                starts.isoformat(),
                starts.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sampling_schedule", code, f"{point}/{parameter}")
    return get_schedule(store, code)


def get_schedule(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("sampling_schedules", "sampling schedule", code)


def list_schedules(
    store: Store, plant_code: str | None = None, active_only: bool = False
) -> list[dict[str, Any]]:
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM sampling_schedules"
        " WHERE (? IS NULL OR plant_code = ?) AND (? = 0 OR active = 1)"
        " ORDER BY next_due_on, code",
        (plant, plant, 1 if active_only else 0),
    )


def schedules_due(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    """Active schedules whose next sample is due, most overdue first."""
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    return store.query_all(
        "SELECT *, CAST(julianday(?) - julianday(next_due_on) AS INTEGER) AS days_overdue"
        " FROM sampling_schedules WHERE active = 1 AND next_due_on <= ?"
        " ORDER BY days_overdue DESC, code",
        (day.isoformat(), day.isoformat()),
    )


def complete_schedule(
    store: Store, actor: str | None, code: str, sample_code: str
) -> dict[str, Any]:
    """Mark a schedule sampled; next due counts from the sampling day.

    The sample must match the schedule's plant and point, and must not
    predate the schedule start: completing with an unrelated bottle
    would falsify the compliance record.
    """
    actor = require_actor(actor)
    with store.transaction():
        schedule = get_schedule(store, code)
        if not schedule["active"]:
            raise conflict(f"sampling schedule {schedule['code']} is inactive")
        sample = get_sample(store, sample_code)
        if sample["plant_code"] != schedule["plant_code"] or sample["point"] != schedule["point"]:
            raise invalid("sample", "does not match the schedule plant and point")
        sampled_day = specs.parse_datetime(str(sample["sampled_at"]), "sampled_at").date()
        if sampled_day.isoformat() < str(schedule["starts_on"]):
            raise invalid("sample", "predates the schedule start")
        next_due = sampled_day + timedelta(days=int(schedule["frequency_days"]))
        store.execute(
            "UPDATE sampling_schedules SET next_due_on = ? WHERE code = ?",
            (next_due.isoformat(), schedule["code"]),
        )
        store.audit(
            actor,
            "complete",
            "sampling_schedule",
            str(schedule["code"]),
            f"sample={sample['code']} next_due_on={next_due.isoformat()}",
        )
    result = get_schedule(store, code)
    result["completed_with_sample"] = sample["code"]
    result["sampled_on"] = sampled_day.isoformat()
    result["was_overdue_days"] = max(
        0, (sampled_day - specs.parse_date(str(schedule["next_due_on"]), "next_due_on")).days
    )
    return result


def set_schedule_active(store: Store, actor: str | None, code: str, active: bool) -> dict[str, Any]:
    actor = require_actor(actor)
    with store.transaction():
        schedule = get_schedule(store, code)
        store.execute(
            "UPDATE sampling_schedules SET active = ? WHERE code = ?",
            (1 if active else 0, schedule["code"]),
        )
        store.audit(
            actor, "active" if active else "deactivate", "sampling_schedule", str(schedule["code"])
        )
    return get_schedule(store, code)


def record_custody(
    store: Store,
    actor: str | None,
    sample_code: str,
    handed_from: str,
    handed_to: str,
    handed_at: str,
    condition: str = "sealed",
    seal_code: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Record one hand-off; the chain must stay in time order.

    The first hand-off must come from the sampler named on the sample,
    and each later one from whoever received it last, so gaps in the
    chain are refused instead of papered over.
    """
    actor = require_actor(actor)
    handed_from = specs.require_text(handed_from, "handed_from", max_length=200)
    handed_to = specs.require_text(handed_to, "handed_to", max_length=200)
    if handed_from == handed_to:
        raise invalid("handed_to", "must differ from handed_from")
    condition = specs.require_choice(condition, specs.CUSTODY_CONDITIONS, "condition")
    at = specs.parse_datetime(handed_at, "handed_at")
    seal_code = seal_code.strip()
    note = note.strip()
    if len(seal_code) > 100 or len(note) > 500:
        raise invalid("seal_code", "seal_code or note is too long")
    with store.transaction():
        sample = get_sample(store, sample_code)
        sampled_at = specs.parse_datetime(str(sample["sampled_at"]), "sampled_at")
        if at < sampled_at:
            raise invalid("handed_at", "must not precede sampling")
        last = store.query_one(
            "SELECT handed_to, handed_at FROM custody_events WHERE sample_code = ?"
            " ORDER BY handed_at DESC, id DESC LIMIT 1",
            (sample["code"],),
        )
        expected_from = str(last["handed_to"]) if last else str(sample["sampler"])
        if handed_from != expected_from:
            raise conflict(f"sample {sample['code']} is held by {expected_from!r}")
        if last and at < specs.parse_datetime(str(last["handed_at"]), "handed_at"):
            raise invalid("handed_at", "must not precede the previous hand-off")
        cursor = store.execute(
            "INSERT INTO custody_events (sample_code, handed_from, handed_to, handed_at,"
            " condition, seal_code, note, actor, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                sample["code"],
                handed_from,
                handed_to,
                specs.format_datetime(at),
                condition,
                seal_code,
                note,
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "custody", "sample", str(sample["code"]), f"{handed_from}->{handed_to}")
        event_id = cursor.lastrowid
    return store.query_one_required(
        "SELECT * FROM custody_events WHERE id = ?", (event_id,), what="custody event row"
    )


def custody_chain(store: Store, sample_code: str) -> dict[str, Any]:
    sample = get_sample(store, sample_code)
    events = store.query_all(
        "SELECT * FROM custody_events WHERE sample_code = ? ORDER BY handed_at, id",
        (sample["code"],),
    )
    damaged = [e for e in events if e["condition"] not in ("sealed", "intact")]
    return {
        "sample_code": sample["code"],
        "sampler": sample["sampler"],
        "sampled_at": sample["sampled_at"],
        "events": events,
        "hand_offs": len(events),
        "current_holder": events[-1]["handed_to"] if events else sample["sampler"],
        "condition_flags": len(damaged),
        "intact": not damaged,
    }
