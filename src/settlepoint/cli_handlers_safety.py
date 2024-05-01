"""CLI handlers for site-safety commands.

Confined-space entry, legionella, lifting, noise and fire
handlers live here, mirroring ``cli_parser_safety``.
"""

from __future__ import annotations

import argparse

from settlepoint import confined, fire, legionella, lifting, noise
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.store import Store


def fire_test(store: Store, args: argparse.Namespace) -> Result:
    result = fire.record_test(
        store,
        args.actor,
        args.code,
        args.call_point,
        args.on_date,
        args.result,
        sounder_ok=not args.sounder_failed,
        note=args.note,
    )
    return negative_if(result, result["result"] == "fail" or not result["sounder_ok"])


SAFETY_HANDLERS: dict[str, Handler] = {
    "entry_issue": call(
        confined.issue_permit,
        "actor",
        "code",
        "plant",
        "location",
        "work",
        "entrants",
        "attendant",
        "rescue_plan",
        "oxygen_pct",
        "h2s_ppm",
        "lel_pct",
        "valid_from",
        "valid_until",
    ),
    "entry_list": call(confined.list_permits, "plant", "status"),
    "entry_close": call(
        confined.close_permit, "actor", "code", closed_at="at", note="note", cancelled="cancelled"
    ),
    "entry_board": call_negative(
        confined.permit_board, lambda r: bool(r["expired_unclosed"]), "plant", "at"
    ),
    "legionella_outlet_add": call(
        legionella.create_outlet,
        "actor",
        "code",
        "plant",
        "location",
        "kind",
        flush_interval_days="flush_interval_days",
    ),
    "legionella_outlets": call(legionella.list_outlets, "plant", "status"),
    "legionella_flush": call_negative(
        legionella.record_flush,
        lambda r: r["temperature_verdict"] == "growth_range",
        "actor",
        "code",
        "outlet",
        "on_date",
        temperature_c="temperature_c",
        flushed_by="flushed_by",
    ),
    "legionella_summary": call_negative(
        legionella.legionella_summary,
        lambda r: r["partial"] or bool(r["overdue"] or r["growth_range"]),
        "plant",
        "as_of",
    ),
    "lifting_add": call(
        lifting.create_equipment,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "swl_kg",
        lifts_people="lifts_people",
    ),
    "lifting_list": call(lifting.list_equipment, "plant", "status"),
    "lifting_examine": call_negative(
        lifting.record_examination,
        lambda r: r["result"] == "fail",
        "actor",
        "code",
        "equipment",
        "on_date",
        "examiner",
        "result",
        defects="defects",
    ),
    "lifting_summary": call_negative(
        lifting.lifting_summary, lambda r: r["partial"] or bool(r["unfit"]), "plant", "as_of"
    ),
    "noise_record": call_negative(
        noise.record_reading,
        lambda r: r["exceeds"],
        "actor",
        "code",
        "plant",
        "location",
        "on_date",
        "period",
        "laeq_db",
        background_db="background_db",
        source="source",
    ),
    "noise_list": call(noise.list_readings, "plant", "period", exceedances_only="exceedances_only"),
    "noise_summary": call_negative(
        noise.noise_summary,
        lambda r: r["partial"] or bool(r["exceedances"]),
        "plant",
        "since",
        "until",
    ),
    "fire_call_point_add": call(
        fire.create_call_point, "actor", "code", "plant", "location", "zone"
    ),
    "fire_call_points": call(fire.list_call_points, "plant", "status"),
    "fire_test": fire_test,
    "fire_summary": call_negative(
        fire.fire_summary,
        lambda r: (
            r["partial"] or bool(r["rotation_overdue"] or r["failed"]) or r["weekly_test_overdue"]
        ),
        "plant",
        "as_of",
    ),
}
