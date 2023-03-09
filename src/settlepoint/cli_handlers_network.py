"""CLI handlers for the sewer network: catchments, manholes, pipes,
inspections, and overflow events.

Handlers are thin: they unpack arguments, call one domain function, and
decide the exit code. All rules live in the domain modules.
"""

from __future__ import annotations

import argparse

from settlepoint import network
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


NETWORK_HANDLERS: dict[str, Handler] = {
    "catchment_add": catchment_add,
    "catchment_list": catchment_list,
    "catchment_show": catchment_show,
    "catchment_status": catchment_status,
}
