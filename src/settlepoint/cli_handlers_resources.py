"""CLI handlers for plant resources: sludge, energy, consents,
purchase orders and tanker scheduling.

Most handlers are one ``call``/``call_negative`` registry entry;
only handlers parsing money or tariff text keep a function body.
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
from settlepoint.cli_support import Handler, Result, call, call_negative, ok
from settlepoint.errors import invalid
from settlepoint.store import Store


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


RESOURCE_HANDLERS: dict[str, Handler] = {
    "sludge_add": call(
        sludge.create_sludge_batch,
        "actor",
        "code",
        "plant",
        "produced_on",
        "wet_tonnes",
        "dry_solids_pct",
        unit_code="unit",
    ),
    "sludge_list": call(sludge.list_sludge_batches, "plant", "status"),
    "sludge_show": call(sludge.get_sludge_batch, "code"),
    "sludge_transition": sludge_transition,
    "sludge_summary": call(sludge.sludge_summary, "plant", since="since", until="until"),
    "manifest_add": call(
        manifests.create_manifest, "actor", "code", "batch", "carrier", "destination", "vehicle"
    ),
    "manifest_list": call(manifests.list_manifests, "batch", "status"),
    "manifest_show": call_negative(
        manifests.get_manifest,
        lambda r: r["variance_pct"] is not None and abs(float(r["variance_pct"])) > 5.0,
        "code",
    ),
    "manifest_transition": call_negative(
        manifests.transition_manifest,
        lambda r: (
            r["status"] == "rejected"
            or (r["variance_pct"] is not None and abs(float(r["variance_pct"])) > 5.0)
        ),
        "actor",
        "code",
        "status",
        at="at",
        received_wet_tonnes="received_wet_tonnes",
        note="note",
    ),
    "manifest_summary": call_negative(
        manifests.manifest_summary,
        lambda r: (
            r["delivered_variance_pct"] is not None
            and abs(float(r["delivered_variance_pct"])) > 5.0
        ),
        "plant",
    ),
    "energy_meter_add": energy_meter_add,
    "energy_meter_list": call(energy.list_meters, "plant", "kind"),
    "energy_record": call(energy.record_reading, "actor", "meter", "date", "consumption"),
    "energy_readings": call(energy.list_readings, "meter", since="since", until="until"),
    "energy_summary": call_negative(
        energy.energy_summary, lambda r: bool(r["partial"]), "plant", "since", "until"
    ),
    "energy_tariff_add": energy_tariff_add,
    "energy_tariffs": call(energy.list_tariff_periods, "meter"),
    "energy_balance": call(energy.net_energy_balance, "plant", "since", "until"),
    "consent_add": call(
        trade.create_consent,
        "actor",
        "code",
        "customer",
        "plant",
        "issued_on",
        "expires_on",
        "max_daily_flow_m3",
    ),
    "consent_list": call(trade.list_consents, "customer", "plant", "status"),
    "consent_show": call(trade.get_consent, "code"),
    "consent_status": call(trade.set_consent_status, "actor", "code", "status"),
    "consent_limit_add": call(
        trade.add_consent_limit, "actor", "consent", "parameter", "limit_value", "unit"
    ),
    "consent_limits": call(trade.list_consent_limits, "consent"),
    "consent_discharge": call_negative(
        trade.record_discharge,
        lambda r: bool(r["over_limit"]),
        "actor",
        "consent",
        "date",
        "flow_m3",
    ),
    "consent_discharges": call_negative(
        trade.list_discharges,
        lambda rows: any(row["over_limit"] for row in rows),
        "consent",
        since="since",
        until="until",
    ),
    "consent_result_add": call(
        trade.add_discharge_result, "actor", "consent", "date", "parameter", "value", "unit"
    ),
    "consent_compliance": call_negative(
        trade.consent_compliance,
        lambda r: not r["compliant"],
        "consent",
        since="since",
        until="until",
    ),
    "consent_tariff_set": consent_tariff_set,
    "consent_tariff": call(charging.get_tariff, "consent"),
    "consent_charge_estimate": call_negative(
        charging.estimate_charge,
        lambda r: bool(r["partial"] or r["exceedance_days"]),
        "consent",
        "since",
        "until",
    ),
    "consent_charge_create": call_negative(
        charging.create_charge,
        lambda r: bool(r["estimate"]["partial"]),
        "actor",
        "code",
        "consent",
        "since",
        "until",
    ),
    "consent_charges": call(charging.list_charges, "consent", "status"),
    "consent_charge_invoice": call(charging.invoice_charge, "actor", "code", "invoice"),
    "consent_charge_void": call(charging.void_charge, "actor", "code"),
    "consent_charge_summary": call(charging.charge_summary, "customer"),
    "po_create": po_create,
    "po_list": call(purchasing.list_orders, "plant", "status"),
    "po_show": call(purchasing.get_order, "code"),
    "po_transition": call(purchasing.transition_order, "actor", "code", "status", "on_date"),
    "po_receive": call(purchasing.receive_line, "actor", "code", "line", "quantity", "on_date"),
    "po_late": call_negative(purchasing.late_orders, bool, "as_of"),
    "tanker_add": call(
        tankers.create_tanker,
        "actor",
        "code",
        "name",
        "capacity_m3",
        compartment_count="compartments",
        home_plant_code="plant",
    ),
    "tanker_list": call(tankers.list_tankers, "status"),
    "tanker_status": call(tankers.set_tanker_status, "actor", "code", "status"),
    "tanker_schedule": call(
        tankers.schedule_job,
        "actor",
        "code",
        "tanker",
        "plant",
        "kind",
        "on_date",
        "volume_m3",
        window_start="window_start",
        window_end="window_end",
        sludge_batch_code="batch",
        chemical_code="chemical",
        destination="destination",
        note="note",
    ),
    "tanker_jobs": call(tankers.list_jobs, "tanker", "plant", "status", "on_date"),
    "tanker_transition": call(
        tankers.transition_job,
        "actor",
        "code",
        "status",
        actual_volume_m3="actual_volume_m3",
        completed_on="completed_on",
    ),
    "tanker_day_plan": call_negative(tankers.day_plan, "partial", "on_date"),
    "tanker_summary": call_negative(
        tankers.tanker_summary,
        lambda r: r["overdue"] > 0 or r["partial"],
        "since",
        "until",
        "as_of",
    ),
    "landbank_field_add": call(
        landbank.create_field,
        "actor",
        "code",
        "name",
        "area_ha",
        nitrogen_limit_kg_ha="nitrogen_limit_kg_ha",
        phosphorus_limit_kg_ha="phosphorus_limit_kg_ha",
    ),
    "landbank_fields": call(landbank.list_fields, "status"),
    "landbank_field_status": call(landbank.set_field_status, "actor", "code", "status"),
    "landbank_apply": call(
        landbank.apply_to_field,
        "actor",
        "code",
        "field",
        "batch",
        "on_date",
        dry_tonnes="dry_tonnes",
        nitrogen_pct="nitrogen_pct",
        phosphorus_pct="phosphorus_pct",
    ),
    "landbank_applications": call(landbank.list_applications, "field"),
    "landbank_summary": call_negative(
        landbank.landbank_summary, lambda r: r["partial"] or bool(r["near_ceiling_fields"]), "as_of"
    ),
    "screenings_record": call(
        screenings.record_load,
        "actor",
        "code",
        "plant",
        "kind",
        "on_date",
        "wet_tonnes",
        washed="washed",
        destination="destination",
        cost="cost",
    ),
    "screenings_list": call(screenings.list_loads, "plant", "kind", "since", "until"),
    "screenings_summary": call_negative(
        screenings.screenings_summary, "partial", "plant", "since", "until"
    ),
    "screenings_trend": call_negative(screenings.screenings_trend, "partial", "plant"),
    "septage_receive": call(
        septage.record_load,
        "actor",
        "code",
        "plant",
        "haulier",
        "source",
        "on_date",
        "volume_m3",
        bod_mg_l="bod_mg_l",
        charge="charge",
    ),
    "septage_list": call(septage.list_loads, "plant", "haulier", "since", "until"),
    "septage_summary": call_negative(septage.septage_summary, "partial", "plant", "since", "until"),
}
