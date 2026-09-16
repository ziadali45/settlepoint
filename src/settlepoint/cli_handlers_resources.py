"""CLI handlers for plant resources: sludge, energy, consents,
purchase orders and tanker scheduling.

Most handlers are one ``call``/``call_negative`` registry entry;
only handlers parsing money or tariff text keep a function body.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    charging,
    charging_charges,
    energy,
    energy_tariffs,
    manifests,
    purchasing,
    sludge,
    specs,
    tanker_jobs,
    tankers,
    trade,
    trade_discharges,
)
from settlepoint.cli_support import (
    Handler,
    Result,
    call,
    call_negative,
    money,
    ok,
    optional_money,
    parsed_lines,
)
from settlepoint.errors import invalid
from settlepoint.store import Store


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
        energy_tariffs.create_tariff_period(
            store,
            args.actor,
            args.code,
            args.meter,
            args.starts_on,
            specs.parse_tariff_millicents(args.tariff, "tariff"),
            ends_on=args.ends_on,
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
    "sludge_transition": call(
        sludge.transition_sludge_batch,
        "actor",
        "code",
        "status",
        disposal_route="disposal_route",
        disposed_on="disposed_on",
        contractor="contractor",
        cost_cents=("cost", optional_money("cost")),
    ),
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
    "energy_tariffs": call(energy_tariffs.list_tariff_periods, "meter"),
    "energy_balance": call(energy_tariffs.net_energy_balance, "plant", "since", "until"),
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
        trade_discharges.record_discharge,
        lambda r: bool(r["over_limit"]),
        "actor",
        "consent",
        "date",
        "flow_m3",
    ),
    "consent_discharges": call_negative(
        trade_discharges.list_discharges,
        lambda rows: any(row["over_limit"] for row in rows),
        "consent",
        since="since",
        until="until",
    ),
    "consent_result_add": call(
        trade_discharges.add_discharge_result,
        "actor",
        "consent",
        "date",
        "parameter",
        "value",
        "unit",
    ),
    "consent_compliance": call_negative(
        trade_discharges.consent_compliance,
        lambda r: not r["compliant"],
        "consent",
        since="since",
        until="until",
    ),
    "consent_tariff_set": call(
        charging.set_tariff,
        "actor",
        "consent",
        fixed_cents=("fixed", money("fixed")),
        reception_cents_per_m3=("reception_per_m3", money("reception")),
        volume_cents_per_m3=("volume_per_m3", money("volume")),
        bod_cents_per_kg=("bod_per_kg", money("bod_per_kg")),
        ss_cents_per_kg=("ss_per_kg", money("ss_per_kg")),
        reference_bod_mg_l="reference_bod_mg_l",
        reference_ss_mg_l="reference_ss_mg_l",
        exceedance_surcharge_pct="exceedance_surcharge_pct",
    ),
    "consent_tariff": call(charging.get_tariff, "consent"),
    "consent_charge_estimate": call_negative(
        charging.estimate_charge,
        lambda r: bool(r["partial"] or r["exceedance_days"]),
        "consent",
        "since",
        "until",
    ),
    "consent_charge_create": call_negative(
        charging_charges.create_charge,
        lambda r: bool(r["estimate"]["partial"]),
        "actor",
        "code",
        "consent",
        "since",
        "until",
    ),
    "consent_charges": call(charging_charges.list_charges, "consent", "status"),
    "consent_charge_invoice": call(charging_charges.invoice_charge, "actor", "code", "invoice"),
    "consent_charge_void": call(charging_charges.void_charge, "actor", "code"),
    "consent_charge_summary": call(charging_charges.charge_summary, "customer"),
    "po_create": call(
        purchasing.create_order,
        "actor",
        "code",
        "plant",
        "supplier",
        ("line", parsed_lines(_parse_po_line)),
        expected_on="expected_on",
    ),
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
        tanker_jobs.schedule_job,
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
    "tanker_jobs": call(tanker_jobs.list_jobs, "tanker", "plant", "status", "on_date"),
    "tanker_transition": call(
        tanker_jobs.transition_job,
        "actor",
        "code",
        "status",
        actual_volume_m3="actual_volume_m3",
        completed_on="completed_on",
    ),
    "tanker_day_plan": call_negative(tanker_jobs.day_plan, "partial", "on_date"),
    "tanker_summary": call_negative(
        tankers.tanker_summary,
        lambda r: r["overdue"] > 0 or r["partial"],
        "since",
        "until",
        "as_of",
    ),
}
