"""CLI handlers for the sewer network: catchments, manholes, pipes,
inspections, overflow events, rehabilitation and growth forecasts.

Most handlers are one ``call``/``call_negative`` registry entry;
only handlers building a parameter object or parsing money keep a
function body.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    flood,
    growth,
    lining,
    lining_runs,
    network,
    network_assets,
    network_events,
    network_overflows,
    rehab,
    specs,
    spill_compliance,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.store import Store


def _assumptions(args: argparse.Namespace) -> growth.GrowthAssumptions:
    return growth.GrowthAssumptions(
        args.growth_pct_per_year, args.development_pe_per_year, args.horizon_years
    )


def catchment_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = growth.catchment_forecast(store, args.code, _assumptions(args), as_of=args.as_of)
    return negative_if(
        result,
        result["partial"]
        or result["bottleneck_reached_year"] is not None
        or result["design_flow_reached_year"] is not None,
    )


def plant_growth_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = growth.plant_growth_forecast(store, args.plant, _assumptions(args), as_of=args.as_of)
    return negative_if(result, result["partial"] or result["design_flow_reached_year"] is not None)


def pipe_rehab_programme(store: Store, args: argparse.Namespace) -> Result:
    budget = specs.parse_money_cents(args.budget, "budget")
    result = rehab.rehab_programme(store, budget, args.catchment, args.as_of)
    return negative_if(result, result["partial"] or result["deferred_count"] > 0)


NETWORK_HANDLERS: dict[str, Handler] = {
    "catchment_add": call(
        network.create_catchment,
        "actor",
        "code",
        "plant",
        "name",
        "area_ha",
        population_equivalent="population_equivalent",
    ),
    "catchment_list": call(network.list_catchments, "plant", "status"),
    "catchment_show": call(network.get_catchment, "code"),
    "catchment_status": call(network.set_catchment_status, "actor", "code", "status"),
    "catchment_forecast": catchment_forecast,
    "catchment_scenarios": call_negative(
        growth.scenario_comparison, "partial", "code", horizon_years="horizon_years", as_of="as_of"
    ),
    "plant_growth_forecast": plant_growth_forecast,
    "manhole_add": call(
        network_assets.create_manhole,
        "actor",
        "code",
        "catchment",
        "depth_m",
        "cover_level_m",
        "invert_level_m",
        location="location",
    ),
    "manhole_list": call(network_assets.list_manholes, "catchment", "status"),
    "manhole_show": call(network_assets.get_manhole, "code"),
    "manhole_status": call(network_assets.set_manhole_status, "actor", "code", "status"),
    "pipe_add": call(
        network_assets.create_pipe,
        "actor",
        "code",
        "upstream",
        "downstream",
        "diameter_mm",
        "length_m",
        "material",
        installed_on="installed_on",
    ),
    "pipe_list": call(network_assets.list_pipes, "catchment", "status", "material"),
    "pipe_show": call(network_assets.get_pipe, "code"),
    "pipe_status": call(network_assets.set_pipe_status, "actor", "code", "status"),
    "pipe_rehab_ranking": call_negative(
        rehab.rehab_ranking,
        lambda r: r["partial"] or r["by_band"].get("critical", 0) > 0,
        "catchment",
        "as_of",
        min_score="min_score",
        limit="limit",
    ),
    "pipe_rehab_programme": pipe_rehab_programme,
    "inspection_add": call(
        network_events.create_inspection,
        "actor",
        "code",
        "pipe",
        "inspected_on",
        "method",
        "condition_grade",
        "inspector",
        defects="defects",
        next_due_on="next_due_on",
    ),
    "inspection_list": call(network_events.list_inspections, "pipe", "min_grade"),
    "inspection_due": call_negative(network_events.inspections_due, bool, "as_of"),
    "inspection_condition": call_negative(
        network_events.condition_summary, lambda r: r["poor_condition_pipes"] > 0, "catchment"
    ),
    "overflow_add": call(
        network_overflows.create_overflow,
        "actor",
        "code",
        "catchment",
        "started_at",
        "cause",
        estimated_volume_m3="estimated_volume_m3",
        manhole_code="manhole",
        receiving_water="receiving_water",
        ended_at="ended_at",
    ),
    "overflow_list": call(
        network_overflows.list_overflows, "catchment", "status", since="since", until="until"
    ),
    "overflow_transition": call(
        network_overflows.transition_overflow,
        "actor",
        "code",
        "status",
        ended_at="ended_at",
        estimated_volume_m3="estimated_volume_m3",
    ),
    "overflow_summary": call_negative(
        network_overflows.overflow_summary,
        lambda r: r["open_events"] > 0,
        "catchment",
        since="since",
        until="until",
    ),
    "overflow_compliance": call_negative(
        spill_compliance.spill_report,
        lambda r: r["assessment"] != "green",
        "catchment",
        "since",
        "until",
        max_spills="max_spills",
        max_duration_hours="max_duration_hours",
    ),
    "overflow_network_compliance": call_negative(
        spill_compliance.network_spill_summary,
        lambda r: r["red"] > 0 or r["amber"] > 0,
        "since",
        "until",
    ),
    "flood_add": call_negative(
        flood.create_defence,
        "at_risk",
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "crest_level_m",
        "design_flood_level_m",
        condition_grade="condition_grade",
        last_inspected_on="last_inspected_on",
    ),
    "flood_list": call(flood.list_defences, "plant", "as_of"),
    "flood_inspect": call_negative(
        flood.inspect_defence,
        "at_risk",
        "actor",
        "code",
        "on_date",
        condition_grade="condition_grade",
        crest_level_m="crest_level_m",
    ),
    "flood_summary": call_negative(
        flood.flood_summary, lambda r: r["partial"] or bool(r["at_risk"]), "plant", "as_of"
    ),
    "lining_project_add": call(
        lining.create_project,
        "actor",
        "code",
        "plant",
        "name",
        contractor="contractor",
        budget="budget",
        planned_start="planned_start",
        planned_end="planned_end",
    ),
    "lining_projects": call(lining.list_projects, "plant", "status"),
    "lining_project_show": call(lining.get_project, "code"),
    "lining_project_status": call(lining.set_project_status, "actor", "code", "status"),
    "lining_run_add": call(
        lining_runs.add_run,
        "actor",
        "code",
        "project",
        "pipe",
        "method",
        "length_m",
        "liner_diameter_mm",
        cost="cost",
    ),
    "lining_runs": call(lining_runs.list_runs, "project", "status"),
    "lining_run_show": call(lining_runs.get_run, "code"),
    "lining_run_advance": call(
        lining_runs.advance_run, "actor", "code", "status", on_date="on_date"
    ),
    "lining_qa": call_negative(
        lining_runs.record_qa_test,
        lambda r: r["result"] == "fail",
        "actor",
        "code",
        "run",
        "tested_on",
        "test_kind",
        "result",
        measured_value="measured_value",
        note="note",
    ),
    "lining_qa_tests": call(lining_runs.list_qa_tests, "run"),
    "lining_summary": call_negative(
        lining.project_summary, lambda r: r["partial"] or r["over_budget"], "code"
    ),
    "lining_forecast": call_negative(
        lining.delivery_forecast, "partial", "code", "metres_per_week"
    ),
    "lining_rehab_summary": call_negative(
        lining.rehab_summary, lambda r: r["partial"] or bool(r["over_budget_projects"]), "plant"
    ),
}
