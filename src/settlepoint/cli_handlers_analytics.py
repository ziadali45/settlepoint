"""CLI handlers for analytical commands (storms, control, forecasts).

Thin like every handler module: unpack, call one domain function,
decide the exit code. A storm that spilled, or a season with
dry-weather spills, is a negative answer (exit 1), not an error.
"""

from __future__ import annotations

import argparse

from settlepoint import storm
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.store import Store


def storm_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        storm.create_storm(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.started_at,
            ended_at=args.ended_at,
            rainfall_mm=args.rainfall_mm,
            peak_flow_m3d=args.peak_flow_m3d,
        )
    )


def storm_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(storm.list_storms(store, args.plant, args.status))


def storm_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(storm.get_storm(store, args.code))


def storm_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        storm.transition_storm(
            store,
            args.actor,
            args.code,
            args.status,
            ended_at=args.ended_at,
            rainfall_mm=args.rainfall_mm,
            peak_flow_m3d=args.peak_flow_m3d,
        )
    )


def storm_report(store: Store, args: argparse.Namespace) -> Result:
    result = storm.storm_report(store, args.code)
    return negative_if(result, not result["spill_free"] or result["exceeded_design_flow"])


def storm_season(store: Store, args: argparse.Namespace) -> Result:
    result = storm.storm_season_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["overflows_outside_storms"] > 0)


ANALYTICS_HANDLERS: dict[str, Handler] = {
    "storm_add": storm_add,
    "storm_list": storm_list,
    "storm_show": storm_show,
    "storm_transition": storm_transition,
    "storm_report": storm_report,
    "storm_season": storm_season,
}
