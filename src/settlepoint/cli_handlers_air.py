"""Handlers for blower optimisation and biosolids QA commands.

Tariff strings are parsed exactly to milli-cents here before the
domain sees them. An observation with problems, a setpoint the
plant is over- or under-aerating against, a staging that wastes
energy, a QA sample that does not pass and a batch that is not
released are negative answers (exit 1), not errors.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    biosolids_qa,
    biosolids_reports,
    biosolids_summary,
    blower_opt,
    blower_reports,
    blower_summary,
    specs,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.store import Store


def _tariff(args: argparse.Namespace) -> int:
    return specs.parse_tariff_millicents(args.tariff, "tariff")


def blower_observe(store: Store, args: argparse.Namespace) -> Result:
    result = blower_opt.record_observation(
        store,
        args.actor,
        args.code,
        args.blower,
        args.on_date,
        args.airflow_nm3_h,
        args.power_kw,
        args.do_mg_l,
        args.bod_removed_kg,
        args.nitrogen_removed_kg,
        run_hours=args.run_hours,
        temperature_c=args.temperature_c,
        flow_m3d=args.flow_m3d,
        tariff_millicents_per_kwh=_tariff(args),
        note=args.note,
    )
    return negative_if(result, bool(result["problems"]))


def blower_setpoint(store: Store, args: argparse.Namespace) -> Result:
    result = blower_reports.recommend_setpoint(
        store,
        args.plant,
        args.bod_load_kg_d,
        args.nitrogen_load_kg_d,
        args.temperature_c,
        srt_days=args.srt_days,
        current_do_mg_l=args.current_do_mg_l,
        tariff_millicents_per_kwh=_tariff(args),
    )
    flags = set(result["flags"])
    return negative_if(
        result, bool(result["partial"] or flags & {"over_aeration", "under_aeration"})
    )


def blower_staging(store: Store, args: argparse.Namespace) -> Result:
    result = blower_reports.staging_analysis(
        store,
        args.plant,
        args.required_airflow_nm3_h,
        current_blowers=args.current_blowers,
        tariff_millicents_per_kwh=_tariff(args),
    )
    return negative_if(
        result, bool(result["partial"] or "restaging_saves_energy" in result["flags"])
    )


BLOWER_HANDLERS: dict[str, Handler] = {
    "blower_add": call(
        blower_opt.create_blower,
        "actor",
        "code",
        "plant",
        "name",
        "rated_airflow_nm3_h",
        "rated_power_kw",
        basin="basin",
        min_turndown_pct="min_turndown_pct",
        design_ote_pct="design_ote_pct",
    ),
    "blower_list": call(blower_opt.list_blowers, "plant", "status"),
    "blower_show": call(blower_opt.get_blower, "code"),
    "blower_status": call(blower_opt.set_blower_status, "actor", "code", "status"),
    "blower_observe": blower_observe,
    "blower_observations": call(blower_opt.list_observations, "plant", "blower", "since", "until"),
    "blower_setpoint": blower_setpoint,
    "blower_staging": blower_staging,
    "blower_summary": call_negative(
        blower_summary.aeration_summary,
        lambda r: r["partial"] or bool(r["problem_counts"]),
        "plant",
        "since",
        "until",
    ),
    "blower_trend": call_negative(blower_summary.aeration_trend, "partial", "plant"),
    "blower_compare": call_negative(
        blower_summary.compare_aeration_plants, "partial", "since", "until"
    ),
}


BIOSOLIDS_HANDLERS: dict[str, Handler] = {
    "biosolids_sample_add": call_negative(
        biosolids_qa.record_sample,
        lambda r: r["verdict"] != "pass",
        "actor",
        "code",
        "batch",
        "on_date",
        "route",
        "dry_solids_pct",
        "volatile_solids_pct",
        "e_coli_cfu_per_g_ds",
        "cadmium_mg_kg_ds",
        "lead_mg_kg_ds",
        "zinc_mg_kg_ds",
        "copper_mg_kg_ds",
        "nickel_mg_kg_ds",
        "mercury_mg_kg_ds",
        "nitrogen_pct_ds",
        "phosphorus_pct_ds",
        vs_reduction_pct="vs_reduction_pct",
        salmonella_detected="salmonella_detected",
        sample_kind="kind",
        supersedes_code="supersedes",
        note="note",
    ),
    "biosolids_samples": call(
        biosolids_reports.list_samples, "plant", "batch", "route", "verdict", "since", "until"
    ),
    "biosolids_sample_show": call_negative(
        biosolids_qa.get_sample, lambda r: r["verdict"] != "pass", "code"
    ),
    "biosolids_limits": call(lambda _store, route: biosolids_qa.route_limits(route), "route"),
    "biosolids_batch": call_negative(
        biosolids_reports.batch_qa,
        lambda r: bool(
            r["partial"]
            or r["release_state"] in {"held", "rejected"}
            or (r["latest_sample"] and r["latest_sample"]["verdict"] != "pass")
        ),
        "code",
    ),
    "biosolids_decide": call_negative(
        biosolids_reports.decide_batch,
        lambda r: r["decision"] != "released",
        "actor",
        "code",
        "batch",
        "decision",
        "on_date",
        reason="reason",
    ),
    "biosolids_decisions": call(biosolids_reports.list_decisions, "batch", "decision"),
    "biosolids_summary": call_negative(
        biosolids_summary.qa_summary,
        lambda r: r["partial"] or bool(r["verdict_counts"]["fail"]),
        "plant",
        "since",
        "until",
    ),
    "biosolids_trend": call_negative(biosolids_summary.qa_trend, "partial", "plant"),
    "biosolids_cohorts": call_negative(
        biosolids_summary.route_cohorts,
        lambda r: r["partial"] or any(c["verdict_counts"]["fail"] for c in r["cohorts"]),
        "plant",
        "since",
        "until",
    ),
    "biosolids_compare": call_negative(
        biosolids_summary.compare_qa_plants, "partial", "since", "until"
    ),
}

AIR_HANDLERS: dict[str, Handler] = {**BLOWER_HANDLERS, **BIOSOLIDS_HANDLERS}
