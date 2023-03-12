"""CLI handlers for the sewer network: catchments, manholes, pipes,
inspections, and overflow events.

Handlers are thin: they unpack arguments, call one domain function, and
decide the exit code. All rules live in the domain modules.
"""

from __future__ import annotations

import argparse

from settlepoint import network, network_assets
from settlepoint.cli_support import Handler, Result, ok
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


NETWORK_HANDLERS: dict[str, Handler] = {
    "catchment_add": catchment_add,
    "catchment_list": catchment_list,
    "catchment_show": catchment_show,
    "catchment_status": catchment_status,
    "manhole_add": manhole_add,
    "manhole_list": manhole_list,
    "manhole_show": manhole_show,
    "manhole_status": manhole_status,
    "pipe_add": pipe_add,
    "pipe_list": pipe_list,
    "pipe_show": pipe_show,
    "pipe_status": pipe_status,
}
