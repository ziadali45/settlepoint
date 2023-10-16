"""CLI handlers for the sewer network: catchments, manholes, pipes,
inspections, overflow events, rehabilitation and growth forecasts.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    flood,
    growth,
    network,
    network_assets,
    network_events,
    network_overflows,
    rehab,
    specs,
    spill_compliance,
)
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.store import Store


def catchment_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network.create_catchment(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.area_ha,
            population_equivalent=args.population_equivalent,
        )
    )


def catchment_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(network.list_catchments(store, args.plant, args.status))


def catchment_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(network.get_catchment(store, args.code))


def catchment_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(network.set_catchment_status(store, args.actor, args.code, args.status))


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


def catchment_scenarios(store: Store, args: argparse.Namespace) -> Result:
    result = growth.scenario_comparison(
        store, args.code, horizon_years=args.horizon_years, as_of=args.as_of
    )
    return negative_if(result, result["partial"])


def plant_growth_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = growth.plant_growth_forecast(store, args.plant, _assumptions(args), as_of=args.as_of)
    return negative_if(result, result["partial"] or result["design_flow_reached_year"] is not None)


def manhole_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_assets.create_manhole(
            store,
            args.actor,
            args.code,
            args.catchment,
            args.depth_m,
            args.cover_level_m,
            args.invert_level_m,
            location=args.location,
        )
    )


def manhole_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.list_manholes(store, args.catchment, args.status))


def manhole_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.get_manhole(store, args.code))


def manhole_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.set_manhole_status(store, args.actor, args.code, args.status))


def pipe_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_assets.create_pipe(
            store,
            args.actor,
            args.code,
            args.upstream,
            args.downstream,
            args.diameter_mm,
            args.length_m,
            args.material,
            installed_on=args.installed_on,
        )
    )


def pipe_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.list_pipes(store, args.catchment, args.status, args.material))


def pipe_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.get_pipe(store, args.code))


def pipe_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_assets.set_pipe_status(store, args.actor, args.code, args.status))


def pipe_rehab_ranking(store: Store, args: argparse.Namespace) -> Result:
    result = rehab.rehab_ranking(
        store, args.catchment, args.as_of, min_score=args.min_score, limit=args.limit
    )
    return negative_if(result, result["partial"] or result["by_band"].get("critical", 0) > 0)


def pipe_rehab_programme(store: Store, args: argparse.Namespace) -> Result:
    budget = specs.parse_money_cents(args.budget, "budget")
    result = rehab.rehab_programme(store, budget, args.catchment, args.as_of)
    return negative_if(result, result["partial"] or result["deferred_count"] > 0)


def inspection_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_events.create_inspection(
            store,
            args.actor,
            args.code,
            args.pipe,
            args.inspected_on,
            args.method,
            args.condition_grade,
            args.inspector,
            defects=args.defects,
            next_due_on=args.next_due_on,
        )
    )


def inspection_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(network_events.list_inspections(store, args.pipe, args.min_grade))


def inspection_due(store: Store, args: argparse.Namespace) -> Result:
    rows = network_events.inspections_due(store, args.as_of)
    return negative_if(rows, bool(rows))


def inspection_condition(store: Store, args: argparse.Namespace) -> Result:
    result = network_events.condition_summary(store, args.catchment)
    return negative_if(result, result["poor_condition_pipes"] > 0)


def overflow_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_overflows.create_overflow(
            store,
            args.actor,
            args.code,
            args.catchment,
            args.started_at,
            args.cause,
            estimated_volume_m3=args.estimated_volume_m3,
            manhole_code=args.manhole,
            receiving_water=args.receiving_water,
            ended_at=args.ended_at,
        )
    )


def overflow_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_overflows.list_overflows(
            store, args.catchment, args.status, since=args.since, until=args.until
        )
    )


def overflow_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        network_overflows.transition_overflow(
            store,
            args.actor,
            args.code,
            args.status,
            ended_at=args.ended_at,
            estimated_volume_m3=args.estimated_volume_m3,
        )
    )


def overflow_summary(store: Store, args: argparse.Namespace) -> Result:
    result = network_overflows.overflow_summary(
        store, args.catchment, since=args.since, until=args.until
    )
    return negative_if(result, result["open_events"] > 0)


def overflow_compliance(store: Store, args: argparse.Namespace) -> Result:
    result = spill_compliance.spill_report(
        store,
        args.catchment,
        args.since,
        args.until,
        max_spills=args.max_spills,
        max_duration_hours=args.max_duration_hours,
    )
    return negative_if(result, result["assessment"] != "green")


def overflow_network_compliance(store: Store, args: argparse.Namespace) -> Result:
    result = spill_compliance.network_spill_summary(store, args.since, args.until)
    return negative_if(result, result["red"] > 0 or result["amber"] > 0)


def flood_add(store: Store, args: argparse.Namespace) -> Result:
    result = flood.create_defence(
        store,
        args.actor,
        args.code,
        args.plant,
        args.name,
        args.kind,
        args.crest_level_m,
        args.design_flood_level_m,
        condition_grade=args.condition_grade,
        last_inspected_on=args.last_inspected_on,
    )
    return negative_if(result, result["at_risk"])


def flood_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(flood.list_defences(store, args.plant, args.as_of))


def flood_inspect(store: Store, args: argparse.Namespace) -> Result:
    result = flood.inspect_defence(
        store,
        args.actor,
        args.code,
        args.on_date,
        condition_grade=args.condition_grade,
        crest_level_m=args.crest_level_m,
    )
    return negative_if(result, result["at_risk"])


def flood_summary(store: Store, args: argparse.Namespace) -> Result:
    result = flood.flood_summary(store, args.plant, args.as_of)
    return negative_if(result, result["partial"] or bool(result["at_risk"]))


NETWORK_HANDLERS: dict[str, Handler] = {
    "catchment_add": catchment_add,
    "catchment_list": catchment_list,
    "catchment_show": catchment_show,
    "catchment_status": catchment_status,
    "catchment_forecast": catchment_forecast,
    "catchment_scenarios": catchment_scenarios,
    "plant_growth_forecast": plant_growth_forecast,
    "manhole_add": manhole_add,
    "manhole_list": manhole_list,
    "manhole_show": manhole_show,
    "manhole_status": manhole_status,
    "pipe_add": pipe_add,
    "pipe_list": pipe_list,
    "pipe_show": pipe_show,
    "pipe_status": pipe_status,
    "pipe_rehab_ranking": pipe_rehab_ranking,
    "pipe_rehab_programme": pipe_rehab_programme,
    "inspection_add": inspection_add,
    "inspection_list": inspection_list,
    "inspection_due": inspection_due,
    "inspection_condition": inspection_condition,
    "overflow_add": overflow_add,
    "overflow_list": overflow_list,
    "overflow_transition": overflow_transition,
    "overflow_summary": overflow_summary,
    "overflow_compliance": overflow_compliance,
    "overflow_network_compliance": overflow_network_compliance,
    "flood_add": flood_add,
    "flood_list": flood_list,
    "flood_inspect": flood_inspect,
    "flood_summary": flood_summary,
}
