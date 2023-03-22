"""CLI handlers for plant resources: sludge and energy.

Handlers are thin: they unpack arguments, call one domain function, and
decide the exit code. All rules live in the domain modules.
"""

from __future__ import annotations

import argparse

from settlepoint import energy, sludge, specs
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.store import Store


def sludge_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        sludge.create_sludge_batch(
            store,
            args.actor,
            args.code,
            args.plant,
            args.produced_on,
            args.wet_tonnes,
            args.dry_solids_pct,
            unit_code=args.unit,
        )
    )


def sludge_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(sludge.list_sludge_batches(store, args.plant, args.status))


def sludge_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(sludge.get_sludge_batch(store, args.code))


def sludge_transition(store: Store, args: argparse.Namespace) -> Result:
    cost = specs.parse_money_cents(args.cost, "cost") if args.cost is not None else None
    return ok(
        sludge.transition_sludge_batch(
            store,
            args.actor,
            args.code,
            args.status,
            disposal_route=args.disposal_route,
            disposed_on=args.disposed_on,
            contractor=args.contractor,
            cost_cents=cost,
        )
    )


def sludge_summary(store: Store, args: argparse.Namespace) -> Result:
    return ok(sludge.sludge_summary(store, args.plant, since=args.since, until=args.until))


def energy_meter_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        energy.create_meter(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.kind,
            tariff_millicents_per_unit=specs.parse_tariff_millicents(args.tariff, "tariff"),
        )
    )


def energy_meter_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(energy.list_meters(store, args.plant, args.kind))


def energy_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(energy.record_reading(store, args.actor, args.meter, args.date, args.consumption))


def energy_readings(store: Store, args: argparse.Namespace) -> Result:
    return ok(energy.list_readings(store, args.meter, since=args.since, until=args.until))


def energy_summary(store: Store, args: argparse.Namespace) -> Result:
    result = energy.energy_summary(store, args.plant, args.since, args.until)
    return negative_if(result, bool(result["partial"]))


RESOURCE_HANDLERS: dict[str, Handler] = {
    "sludge_add": sludge_add,
    "sludge_list": sludge_list,
    "sludge_show": sludge_show,
    "sludge_transition": sludge_transition,
    "sludge_summary": sludge_summary,
    "energy_meter_add": energy_meter_add,
    "energy_meter_list": energy_meter_list,
    "energy_record": energy_record,
    "energy_readings": energy_readings,
    "energy_summary": energy_summary,
}
