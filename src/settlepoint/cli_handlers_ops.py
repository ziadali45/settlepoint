"""CLI handlers for plant operations: plants, units, assets, permits,
samples, compliance, chemicals, stock, alarms and odour complaints.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    __version__,
    alarms,
    asset_life,
    assets,
    bunds,
    chemicals,
    compliance,
    compliance_stats,
    condition,
    data_quality,
    deliveries,
    dosing,
    forecast,
    generators,
    health,
    lab_qa,
    metrics,
    odour,
    plants,
    pumps,
    renewal_forecast,
    renewals,
    sampling,
    specs,
    vibration,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if, ok
from settlepoint.store import Store


def init(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        {"database": str(store.path), "integrity": store.integrity_check(), "version": __version__}
    )


def version(store: Store, args: argparse.Namespace) -> Result:
    return ok({"version": __version__})


def metrics_report(store: Store, args: argparse.Namespace) -> Result:
    collected = metrics.collect_metrics(store)
    if args.format == "prometheus":
        return ok({"format": "prometheus", "text": metrics.render_prometheus(collected)})
    return ok({"format": "json", "metrics": collected})


def asset_financials(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        asset_life.set_asset_financials(
            store,
            args.actor,
            args.code,
            specs.parse_money_cents(args.purchase_cost, "purchase_cost"),
            args.useful_life_years,
            residual_value_cents=specs.parse_money_cents(args.residual_value, "residual_value"),
            replacement_cost_cents=specs.parse_money_cents(
                args.replacement_cost, "replacement_cost"
            ),
        )
    )


def asset_condition(store: Store, args: argparse.Namespace) -> Result:
    result = condition.remaining_life(store, args.code, args.as_of)
    result["history"] = condition.list_assessments(store, args.code)
    return negative_if(result, result["partial"] or bool(result.get("already_past_threshold")))


def generator_test_add(store: Store, args: argparse.Namespace) -> Result:
    result = generators.record_test(
        store,
        args.actor,
        args.code,
        args.asset,
        args.tested_on,
        args.load_pct,
        args.duration_min,
        fuel_litres=args.fuel_litres,
        fuel_tank_litres=args.fuel_tank_litres,
        started_ok=not args.failed_to_start,
        transferred=args.transferred,
        note=args.note,
    )
    return negative_if(result, not result["successful"])


def schedule_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, False))


def schedule_activate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, True))


def chemical_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        chemicals.create_chemical(
            store,
            args.actor,
            args.code,
            args.name,
            args.unit,
            reorder_level=args.reorder_level,
            unit_cost_cents=specs.parse_money_cents(args.unit_cost, "unit_cost"),
        )
    )


def bund_inspect(store: Store, args: argparse.Namespace) -> Result:
    result = bunds.record_inspection(
        store,
        args.actor,
        args.code,
        args.chemical,
        args.on_date,
        args.bund_capacity_litres,
        args.largest_container_litres,
        integrity_ok=not args.integrity_failed,
        rainwater_present=args.rainwater_present,
        defects=args.defects,
        interval_days=args.interval_days,
    )
    return negative_if(result, not result["passed"])


def delivery_record(store: Store, args: argparse.Namespace) -> Result:
    result = deliveries.record_delivery(
        store,
        args.actor,
        args.code,
        args.plant,
        args.chemical,
        args.supplier,
        args.on_date,
        args.quantity,
        args.concentration_pct,
        args.spec_min_pct,
        args.spec_max_pct,
        receive_into_stock=not args.no_stock,
    )
    return negative_if(result, not result["accepted"])


OPERATIONS_HANDLERS: dict[str, Handler] = {
    "init": init,
    "version": version,
    "health": call_negative(health.health_report, lambda r: r["status"] != "ok"),
    "metrics": metrics_report,
    "data_quality": call_negative(
        data_quality.data_quality_report, lambda r: r["total_issues"] > 0, "as_of", "stale_days"
    ),
    "plant_add": call(plants.create_plant, "actor", "code", "name", "design_flow_m3d"),
    "plant_list": call(plants.list_plants, "status"),
    "plant_show": call(plants.get_plant, "code"),
    "plant_status": call(plants.set_plant_status, "actor", "code", "status"),
    "plant_capacity": call(plants.plant_capacity, "code"),
    "unit_add": call(plants.create_unit, "actor", "code", "plant", "name", "kind", "capacity_m3d"),
    "unit_list": call(plants.list_units, "plant", "status"),
    "unit_status": call(plants.set_unit_status, "actor", "code", "status"),
    "asset_add": call(
        assets.create_asset,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        unit_code="unit",
        criticality="criticality",
        installed_on="installed_on",
        next_service_on="next_service_on",
    ),
    "asset_list": call(assets.list_assets, "plant", "status", "criticality"),
    "asset_show": call(assets.get_asset, "code"),
    "asset_status": call(assets.set_asset_status, "actor", "code", "status"),
    "asset_service": call(assets.record_service, "actor", "code", "next_service_on"),
    "asset_service_due": call_negative(assets.service_due, bool, "as_of"),
    "asset_financials": asset_financials,
    "asset_depreciation": call_negative(
        asset_life.asset_depreciation, lambda r: bool(r["past_end_of_life"]), "code", as_of="as_of"
    ),
    "asset_forecast": call_negative(
        asset_life.replacement_forecast,
        lambda r: r["overdue_count"] > 0,
        "plant",
        horizon_years="horizon_years",
        as_of="as_of",
    ),
    "asset_assess": call_negative(
        condition.record_assessment,
        lambda r: int(r["grade"]) >= 4,
        "actor",
        "code",
        "asset",
        "assessed_on",
        "grade",
        inspector="inspector",
        notes="notes",
    ),
    "asset_condition": asset_condition,
    "condition_overview": call_negative(
        condition.condition_overview, lambda r: bool(r["poor_or_failed"]), "plant"
    ),
    "pump_record": call(
        pumps.record_run,
        "actor",
        "code",
        "on_date",
        "run_hours",
        starts="starts",
        volume_pumped_m3="volume_m3",
        energy_kwh="energy_kwh",
    ),
    "pump_runs": call(pumps.list_runs, "asset", "since", "until"),
    "pump_efficiency": call_negative(
        pumps.pump_efficiency,
        lambda r: r["partial"] or bool(r["short_cycling_pumps"]),
        "plant",
        "since",
        "until",
    ),
    "pump_duty_balance": call_negative(
        pumps.duty_balance, lambda r: r["partial"] or not r["balanced"], "plant", "since", "until"
    ),
    "generator_test_add": generator_test_add,
    "generator_tests": call(generators.list_tests, "asset", failures_only="failures_only"),
    "generator_compliance": call_negative(
        generators.generator_compliance,
        lambda r: r["partial"] or bool(r["non_compliant"]),
        "plant",
        "as_of",
    ),
    "vibration_record": call_negative(
        vibration.record_reading,
        lambda r: r["zone"] in ("unsatisfactory", "unacceptable"),
        "actor",
        "code",
        "asset",
        "on_date",
        "velocity_mm_s",
        bearing_temperature_c="bearing_temperature_c",
        note="note",
    ),
    "vibration_readings": call(vibration.list_readings, "asset"),
    "vibration_summary": call_negative(
        vibration.vibration_summary,
        lambda r: (
            r["partial"] or bool(r["unsatisfactory_or_worse"] or r["doubled"] or r["bearing_hot"])
        ),
        "plant",
    ),
    "permit_add": call(
        compliance.create_permit, "actor", "code", "plant", "authority", "issued_on", "expires_on"
    ),
    "permit_list": call(compliance.list_permits, "plant", "status"),
    "permit_status": call(compliance.set_permit_status, "actor", "code", "status"),
    "permit_limit_add": call(
        compliance.add_permit_limit,
        "actor",
        "permit",
        "parameter",
        "limit_value",
        "unit",
        "averaging",
    ),
    "permit_limits": call(compliance.list_permit_limits, "permit"),
    "permit_renewal_add": call(
        renewals.create_renewal, "actor", "code", "permit", "requested_expires_on"
    ),
    "permit_renewals": call(renewals.list_renewals, "permit", "status"),
    "permit_renewal_transition": call_negative(
        renewals.transition_renewal,
        lambda r: r["status"] == "rejected",
        "actor",
        "code",
        "status",
        on_date="on_date",
        note="note",
    ),
    "permit_expiring": call_negative(
        renewals.permits_expiring,
        lambda rows: any(row["open_renewal"] is None for row in rows),
        "within_days",
        as_of="as_of",
    ),
    "permit_renewal_forecast": call_negative(
        renewal_forecast.renewal_forecast,
        lambda r: r["urgent"] > 0,
        "as_of",
        lead_days="lead_days",
        buffer_days="buffer_days",
        horizon_days="horizon_days",
    ),
    "permit_renewal_worklist": call_negative(
        renewal_forecast.renewal_worklist,
        lambda r: r["not_started_count"] > 0,
        "as_of",
        lead_days="lead_days",
        buffer_days="buffer_days",
        within_days="within_days",
    ),
    "permit_statistics": call_negative(
        compliance_stats.compliance_statistics,
        lambda r: r["partial"] or r["percentile_compliant"] is False or r["rolling_breaches"] > 0,
        "code",
        "parameter",
        percentile_standard="percentile",
        rolling_window="rolling_window",
        since="since",
        until="until",
    ),
    "sample_add": call(
        compliance.create_sample,
        "actor",
        "code",
        "plant",
        "point",
        "sampled_at",
        "sampler",
        unit_code="unit",
    ),
    "sample_list": call(compliance.list_samples, "plant", "point", "limit"),
    "result_add": call(
        compliance.add_result, "actor", "sample", "parameter", "value", "unit", "method"
    ),
    "result_list": call(compliance.list_results, "sample"),
    "sample_custody": call_negative(
        sampling.record_custody,
        lambda r: r["condition"] not in ("sealed", "intact"),
        "actor",
        "sample",
        "handed_from",
        "handed_to",
        "at",
        condition="condition",
        seal_code="seal_code",
        note="note",
    ),
    "sample_custody_chain": call_negative(
        sampling.custody_chain, lambda r: not r["intact"], "sample"
    ),
    "qa_add": call_negative(
        lab_qa.record_check,
        lambda r: not r["passed"],
        "actor",
        "code",
        "plant",
        "parameter",
        "kind",
        "checked_on",
        "expected",
        "measured",
        analyst="analyst",
        note="note",
    ),
    "qa_list": call(
        lab_qa.list_checks, "plant", "kind", "parameter", failures_only="failures_only"
    ),
    "qa_summary": call_negative(
        lab_qa.qa_summary, lambda r: r["partial"] or r["failed"] > 0, "plant", "since", "until"
    ),
    "schedule_add": call(
        sampling.create_schedule,
        "actor",
        "code",
        "plant",
        "point",
        "parameter",
        "frequency_days",
        "starts_on",
    ),
    "schedule_list": call(sampling.list_schedules, "plant", "active_only"),
    "schedule_due": call_negative(sampling.schedules_due, bool, "as_of"),
    "schedule_complete": call_negative(
        sampling.complete_schedule, lambda r: r["was_overdue_days"] > 0, "actor", "code", "sample"
    ),
    "schedule_deactivate": schedule_deactivate,
    "schedule_activate": schedule_activate,
    "compliance_check": call_negative(
        compliance.compliance_check,
        lambda r: not bool(r["compliant"]),
        "plant",
        since="since",
        until="until",
    ),
    "removal": call_negative(
        compliance.removal_efficiency,
        lambda r: r["removal_pct"] is None,
        "plant",
        "parameter",
        on_date="on_date",
    ),
    "chemical_add": chemical_add,
    "chemical_list": call(chemicals.list_chemicals),
    "bund_inspect": bund_inspect,
    "bund_inspections": call(bunds.list_inspections, "chemical"),
    "bund_summary": call_negative(
        bunds.bund_summary, lambda r: r["partial"] or bool(r["failed"] or r["overdue"]), "as_of"
    ),
    "delivery_record": delivery_record,
    "delivery_list": call(
        deliveries.list_deliveries, "chemical", "supplier", rejected_only="rejected_only"
    ),
    "delivery_summary": call_negative(
        deliveries.delivery_summary,
        lambda r: r["partial"] or r["rejected"] > 0,
        "chemical",
        "since",
        "until",
    ),
    "stock_receive": call(
        chemicals.receive_stock, "actor", "plant", "chemical", "quantity", "note"
    ),
    "stock_dose": call(chemicals.dose_chemical, "actor", "plant", "chemical", "quantity", "note"),
    "stock_adjust": call(
        chemicals.adjust_stock, "actor", "plant", "chemical", "delta", "reason", "note"
    ),
    "stock_list": call(chemicals.list_stock, "plant"),
    "stock_reorder": call_negative(chemicals.reorder_alerts, bool, "plant"),
    "stock_movements": call(chemicals.list_movements, "plant", "limit"),
    "dosing_target": call(
        dosing.set_dosing_target, "actor", "plant", "chemical", "target_mg_per_l", "tolerance_pct"
    ),
    "dosing_check": call_negative(
        dosing.dosing_check,
        lambda r: bool(r["breach_days"] or r["unassessed_days"]),
        "plant",
        "chemical",
        "since",
        "until",
    ),
    "stock_forecast": call_negative(
        forecast.chemical_forecast,
        lambda r: r["reorder_now"] or r["partial"],
        "plant",
        "chemical",
        window_days="window_days",
        horizon_days="horizon_days",
        safety_pct="safety_pct",
        lead_time_days="lead_time_days",
    ),
    "stock_forecast_all": call_negative(
        forecast.plant_forecast,
        lambda r: bool(r["urgent"] or r["unforecastable"]),
        "plant",
        window_days="window_days",
        horizon_days="horizon_days",
    ),
    "alarm_raise": call_negative(
        alarms.raise_alarm,
        lambda r: r["severity"] in ("high", "critical"),
        "actor",
        "code",
        "plant",
        "source",
        severity="severity",
        message="message",
        asset_code="asset",
        raised_at="raised_at",
    ),
    "alarm_list": call_negative(
        alarms.list_alarms,
        lambda rows: any(row["status"] == "active" for row in rows),
        "plant",
        "status",
        "severity",
    ),
    "alarm_acknowledge": call(alarms.acknowledge_alarm, "actor", "code", "at"),
    "alarm_shelve": call(alarms.shelve_alarm, "actor", "code", "hours", "at"),
    "alarm_clear": call(alarms.clear_alarm, "actor", "code", "at"),
    "alarm_summary": call_negative(
        alarms.alarm_summary, lambda r: bool(r["escalated"]), "plant", "as_of"
    ),
    "odour_add": call(
        odour.create_complaint,
        "actor",
        "code",
        "plant",
        "received_at",
        complainant="complainant",
        location="location",
        source="source",
        intensity="intensity",
        wind_direction="wind_direction",
        description="description",
    ),
    "odour_list": call(odour.list_complaints, "plant", "status", "source"),
    "odour_transition": call(
        odour.transition_complaint, "actor", "code", "status", at="at", resolution="resolution"
    ),
    "odour_summary": call_negative(
        odour.odour_summary, lambda r: r["open"] > 0 or r["partial"], "plant", "since", "until"
    ),
}
