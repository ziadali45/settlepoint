"""CLI handlers for plant resources: sludge, energy, consents,
purchase orders and tanker scheduling.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    charging,
    energy,
    landbank,
    manifests,
    purchasing,
    screenings,
    septage,
    sludge,
    specs,
    tankers,
    trade,
)
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.errors import invalid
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


def manifest_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        manifests.create_manifest(
            store, args.actor, args.code, args.batch, args.carrier, args.destination, args.vehicle
        )
    )


def manifest_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(manifests.list_manifests(store, args.batch, args.status))


def manifest_show(store: Store, args: argparse.Namespace) -> Result:
    result = manifests.get_manifest(store, args.code)
    variance = result["variance_pct"]
    return negative_if(result, variance is not None and abs(float(variance)) > 5.0)


def manifest_transition(store: Store, args: argparse.Namespace) -> Result:
    result = manifests.transition_manifest(
        store,
        args.actor,
        args.code,
        args.status,
        at=args.at,
        received_wet_tonnes=args.received_wet_tonnes,
        note=args.note,
    )
    variance = result["variance_pct"]
    return negative_if(
        result,
        result["status"] == "rejected" or (variance is not None and abs(float(variance)) > 5.0),
    )


def manifest_summary(store: Store, args: argparse.Namespace) -> Result:
    result = manifests.manifest_summary(store, args.plant)
    variance = result["delivered_variance_pct"]
    return negative_if(result, variance is not None and abs(float(variance)) > 5.0)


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


def energy_tariff_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        energy.create_tariff_period(
            store,
            args.actor,
            args.code,
            args.meter,
            args.starts_on,
            specs.parse_tariff_millicents(args.tariff, "tariff"),
            ends_on=args.ends_on,
        )
    )


def energy_tariffs(store: Store, args: argparse.Namespace) -> Result:
    return ok(energy.list_tariff_periods(store, args.meter))


def energy_balance(store: Store, args: argparse.Namespace) -> Result:
    return ok(energy.net_energy_balance(store, args.plant, args.since, args.until))


def consent_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        trade.create_consent(
            store,
            args.actor,
            args.code,
            args.customer,
            args.plant,
            args.issued_on,
            args.expires_on,
            args.max_daily_flow_m3,
        )
    )


def consent_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(trade.list_consents(store, args.customer, args.plant, args.status))


def consent_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(trade.get_consent(store, args.code))


def consent_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(trade.set_consent_status(store, args.actor, args.code, args.status))


def consent_limit_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        trade.add_consent_limit(
            store, args.actor, args.consent, args.parameter, args.limit_value, args.unit
        )
    )


def consent_limits(store: Store, args: argparse.Namespace) -> Result:
    return ok(trade.list_consent_limits(store, args.consent))


def consent_discharge(store: Store, args: argparse.Namespace) -> Result:
    result = trade.record_discharge(store, args.actor, args.consent, args.date, args.flow_m3)
    return negative_if(result, bool(result["over_limit"]))


def consent_discharges(store: Store, args: argparse.Namespace) -> Result:
    rows = trade.list_discharges(store, args.consent, since=args.since, until=args.until)
    return negative_if(rows, any(row["over_limit"] for row in rows))


def consent_result_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        trade.add_discharge_result(
            store, args.actor, args.consent, args.date, args.parameter, args.value, args.unit
        )
    )


def consent_compliance(store: Store, args: argparse.Namespace) -> Result:
    result = trade.consent_compliance(store, args.consent, since=args.since, until=args.until)
    return negative_if(result, not result["compliant"])


def consent_tariff_set(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        charging.set_tariff(
            store,
            args.actor,
            args.consent,
            fixed_cents=specs.parse_money_cents(args.fixed, "fixed"),
            reception_cents_per_m3=specs.parse_money_cents(args.reception_per_m3, "reception"),
            volume_cents_per_m3=specs.parse_money_cents(args.volume_per_m3, "volume"),
            bod_cents_per_kg=specs.parse_money_cents(args.bod_per_kg, "bod_per_kg"),
            ss_cents_per_kg=specs.parse_money_cents(args.ss_per_kg, "ss_per_kg"),
            reference_bod_mg_l=args.reference_bod_mg_l,
            reference_ss_mg_l=args.reference_ss_mg_l,
            exceedance_surcharge_pct=args.exceedance_surcharge_pct,
        )
    )


def consent_tariff(store: Store, args: argparse.Namespace) -> Result:
    return ok(charging.get_tariff(store, args.consent))


def consent_charge_estimate(store: Store, args: argparse.Namespace) -> Result:
    result = charging.estimate_charge(store, args.consent, args.since, args.until)
    return negative_if(result, bool(result["partial"] or result["exceedance_days"]))


def consent_charge_create(store: Store, args: argparse.Namespace) -> Result:
    result = charging.create_charge(
        store, args.actor, args.code, args.consent, args.since, args.until
    )
    return negative_if(result, bool(result["estimate"]["partial"]))


def consent_charges(store: Store, args: argparse.Namespace) -> Result:
    return ok(charging.list_charges(store, args.consent, args.status))


def consent_charge_invoice(store: Store, args: argparse.Namespace) -> Result:
    return ok(charging.invoice_charge(store, args.actor, args.code, args.invoice))


def consent_charge_void(store: Store, args: argparse.Namespace) -> Result:
    return ok(charging.void_charge(store, args.actor, args.code))


def consent_charge_summary(store: Store, args: argparse.Namespace) -> Result:
    return ok(charging.charge_summary(store, args.customer))


def _parse_po_line(raw: str) -> tuple[str, float, int]:
    parts = raw.split("|")
    if len(parts) != 3:
        raise invalid("line", "expected 'CHEMICAL|quantity|unit-cost-usd'")
    chemical, quantity, cost = parts
    try:
        parsed_quantity = float(quantity)
    except ValueError:
        raise invalid("line", "quantity must be a number") from None
    return chemical.strip(), parsed_quantity, specs.parse_money_cents(cost, "line")


def po_create(store: Store, args: argparse.Namespace) -> Result:
    lines = [_parse_po_line(raw) for raw in args.line]
    return ok(
        purchasing.create_order(
            store,
            args.actor,
            args.code,
            args.plant,
            args.supplier,
            lines,
            expected_on=args.expected_on,
        )
    )


def po_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(purchasing.list_orders(store, args.plant, args.status))


def po_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(purchasing.get_order(store, args.code))


def po_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(purchasing.transition_order(store, args.actor, args.code, args.status, args.on_date))


def po_receive(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        purchasing.receive_line(
            store, args.actor, args.code, args.line, args.quantity, args.on_date
        )
    )


def po_late(store: Store, args: argparse.Namespace) -> Result:
    rows = purchasing.late_orders(store, args.as_of)
    return negative_if(rows, bool(rows))


def tanker_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        tankers.create_tanker(
            store,
            args.actor,
            args.code,
            args.name,
            args.capacity_m3,
            compartment_count=args.compartments,
            home_plant_code=args.plant,
        )
    )


def tanker_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(tankers.list_tankers(store, args.status))


def tanker_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(tankers.set_tanker_status(store, args.actor, args.code, args.status))


def tanker_schedule(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        tankers.schedule_job(
            store,
            args.actor,
            args.code,
            args.tanker,
            args.plant,
            args.kind,
            args.on_date,
            args.volume_m3,
            window_start=args.window_start,
            window_end=args.window_end,
            sludge_batch_code=args.batch,
            chemical_code=args.chemical,
            destination=args.destination,
            note=args.note,
        )
    )


def tanker_jobs(store: Store, args: argparse.Namespace) -> Result:
    return ok(tankers.list_jobs(store, args.tanker, args.plant, args.status, args.on_date))


def tanker_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        tankers.transition_job(
            store,
            args.actor,
            args.code,
            args.status,
            actual_volume_m3=args.actual_volume_m3,
            completed_on=args.completed_on,
        )
    )


def tanker_day_plan(store: Store, args: argparse.Namespace) -> Result:
    result = tankers.day_plan(store, args.on_date)
    return negative_if(result, result["partial"])


def tanker_summary(store: Store, args: argparse.Namespace) -> Result:
    result = tankers.tanker_summary(store, args.since, args.until, args.as_of)
    return negative_if(result, result["overdue"] > 0 or result["partial"])


def landbank_field_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        landbank.create_field(
            store,
            args.actor,
            args.code,
            args.name,
            args.area_ha,
            nitrogen_limit_kg_ha=args.nitrogen_limit_kg_ha,
            phosphorus_limit_kg_ha=args.phosphorus_limit_kg_ha,
        )
    )


def landbank_fields(store: Store, args: argparse.Namespace) -> Result:
    return ok(landbank.list_fields(store, args.status))


def landbank_field_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(landbank.set_field_status(store, args.actor, args.code, args.status))


def landbank_apply(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        landbank.apply_to_field(
            store,
            args.actor,
            args.code,
            args.field,
            args.batch,
            args.on_date,
            dry_tonnes=args.dry_tonnes,
            nitrogen_pct=args.nitrogen_pct,
            phosphorus_pct=args.phosphorus_pct,
        )
    )


def landbank_applications(store: Store, args: argparse.Namespace) -> Result:
    return ok(landbank.list_applications(store, args.field))


def landbank_summary(store: Store, args: argparse.Namespace) -> Result:
    result = landbank.landbank_summary(store, args.as_of)
    return negative_if(result, result["partial"] or bool(result["near_ceiling_fields"]))


def screenings_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        screenings.record_load(
            store,
            args.actor,
            args.code,
            args.plant,
            args.kind,
            args.on_date,
            args.wet_tonnes,
            washed=args.washed,
            destination=args.destination,
            cost=args.cost,
        )
    )


def screenings_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(screenings.list_loads(store, args.plant, args.kind, args.since, args.until))


def screenings_summary(store: Store, args: argparse.Namespace) -> Result:
    result = screenings.screenings_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"])


def screenings_trend(store: Store, args: argparse.Namespace) -> Result:
    result = screenings.screenings_trend(store, args.plant)
    return negative_if(result, result["partial"])


def septage_receive(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        septage.record_load(
            store,
            args.actor,
            args.code,
            args.plant,
            args.haulier,
            args.source,
            args.on_date,
            args.volume_m3,
            bod_mg_l=args.bod_mg_l,
            charge=args.charge,
        )
    )


def septage_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(septage.list_loads(store, args.plant, args.haulier, args.since, args.until))


def septage_summary(store: Store, args: argparse.Namespace) -> Result:
    result = septage.septage_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"])


RESOURCE_HANDLERS: dict[str, Handler] = {
    "sludge_add": sludge_add,
    "sludge_list": sludge_list,
    "sludge_show": sludge_show,
    "sludge_transition": sludge_transition,
    "sludge_summary": sludge_summary,
    "manifest_add": manifest_add,
    "manifest_list": manifest_list,
    "manifest_show": manifest_show,
    "manifest_transition": manifest_transition,
    "manifest_summary": manifest_summary,
    "energy_meter_add": energy_meter_add,
    "energy_meter_list": energy_meter_list,
    "energy_record": energy_record,
    "energy_readings": energy_readings,
    "energy_summary": energy_summary,
    "energy_tariff_add": energy_tariff_add,
    "energy_tariffs": energy_tariffs,
    "energy_balance": energy_balance,
    "consent_add": consent_add,
    "consent_list": consent_list,
    "consent_show": consent_show,
    "consent_status": consent_status,
    "consent_limit_add": consent_limit_add,
    "consent_limits": consent_limits,
    "consent_discharge": consent_discharge,
    "consent_discharges": consent_discharges,
    "consent_result_add": consent_result_add,
    "consent_compliance": consent_compliance,
    "consent_tariff_set": consent_tariff_set,
    "consent_tariff": consent_tariff,
    "consent_charge_estimate": consent_charge_estimate,
    "consent_charge_create": consent_charge_create,
    "consent_charges": consent_charges,
    "consent_charge_invoice": consent_charge_invoice,
    "consent_charge_void": consent_charge_void,
    "consent_charge_summary": consent_charge_summary,
    "po_create": po_create,
    "po_list": po_list,
    "po_show": po_show,
    "po_transition": po_transition,
    "po_receive": po_receive,
    "po_late": po_late,
    "tanker_add": tanker_add,
    "tanker_list": tanker_list,
    "tanker_status": tanker_status,
    "tanker_schedule": tanker_schedule,
    "tanker_jobs": tanker_jobs,
    "tanker_transition": tanker_transition,
    "tanker_day_plan": tanker_day_plan,
    "tanker_summary": tanker_summary,
    "landbank_field_add": landbank_field_add,
    "landbank_fields": landbank_fields,
    "landbank_field_status": landbank_field_status,
    "landbank_apply": landbank_apply,
    "landbank_applications": landbank_applications,
    "landbank_summary": landbank_summary,
    "screenings_record": screenings_record,
    "screenings_list": screenings_list,
    "screenings_summary": screenings_summary,
    "screenings_trend": screenings_trend,
    "septage_receive": septage_receive,
    "septage_list": septage_list,
    "septage_summary": septage_summary,
}
