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
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.store import Store


def init(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        {"database": str(store.path), "integrity": store.integrity_check(), "version": __version__}
    )


def version(store: Store, args: argparse.Namespace) -> Result:
    return ok({"version": __version__})


def health_check(store: Store, args: argparse.Namespace) -> Result:
    report = health.health_report(store)
    return negative_if(report, report["status"] != "ok")


def metrics_report(store: Store, args: argparse.Namespace) -> Result:
    collected = metrics.collect_metrics(store)
    if args.format == "prometheus":
        return ok({"format": "prometheus", "text": metrics.render_prometheus(collected)})
    return ok({"format": "json", "metrics": collected})


def data_quality_report(store: Store, args: argparse.Namespace) -> Result:
    result = data_quality.data_quality_report(store, args.as_of, args.stale_days)
    return negative_if(result, result["total_issues"] > 0)


def plant_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.create_plant(store, args.actor, args.code, args.name, args.design_flow_m3d))


def plant_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.list_plants(store, args.status))


def plant_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.get_plant(store, args.code))


def plant_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.set_plant_status(store, args.actor, args.code, args.status))


def plant_capacity(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.plant_capacity(store, args.code))


def unit_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        plants.create_unit(
            store, args.actor, args.code, args.plant, args.name, args.kind, args.capacity_m3d
        )
    )


def unit_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.list_units(store, args.plant, args.status))


def unit_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(plants.set_unit_status(store, args.actor, args.code, args.status))


def asset_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        assets.create_asset(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.kind,
            unit_code=args.unit,
            criticality=args.criticality,
            installed_on=args.installed_on,
            next_service_on=args.next_service_on,
        )
    )


def asset_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(assets.list_assets(store, args.plant, args.status, args.criticality))


def asset_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(assets.get_asset(store, args.code))


def asset_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(assets.set_asset_status(store, args.actor, args.code, args.status))


def asset_service(store: Store, args: argparse.Namespace) -> Result:
    return ok(assets.record_service(store, args.actor, args.code, args.next_service_on))


def asset_service_due(store: Store, args: argparse.Namespace) -> Result:
    rows = assets.service_due(store, args.as_of)
    return negative_if(rows, bool(rows))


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


def asset_depreciation(store: Store, args: argparse.Namespace) -> Result:
    result = asset_life.asset_depreciation(store, args.code, as_of=args.as_of)
    return negative_if(result, bool(result["past_end_of_life"]))


def asset_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = asset_life.replacement_forecast(
        store, args.plant, horizon_years=args.horizon_years, as_of=args.as_of
    )
    return negative_if(result, result["overdue_count"] > 0)


def asset_assess(store: Store, args: argparse.Namespace) -> Result:
    result = condition.record_assessment(
        store,
        args.actor,
        args.code,
        args.asset,
        args.assessed_on,
        args.grade,
        inspector=args.inspector,
        notes=args.notes,
    )
    return negative_if(result, int(result["grade"]) >= 4)


def asset_condition(store: Store, args: argparse.Namespace) -> Result:
    result = condition.remaining_life(store, args.code, args.as_of)
    result["history"] = condition.list_assessments(store, args.code)
    return negative_if(result, result["partial"] or bool(result.get("already_past_threshold")))


def condition_overview(store: Store, args: argparse.Namespace) -> Result:
    result = condition.condition_overview(store, args.plant)
    return negative_if(result, bool(result["poor_or_failed"]))


def pump_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        pumps.record_run(
            store,
            args.actor,
            args.code,
            args.on_date,
            args.run_hours,
            starts=args.starts,
            volume_pumped_m3=args.volume_m3,
            energy_kwh=args.energy_kwh,
        )
    )


def pump_runs(store: Store, args: argparse.Namespace) -> Result:
    return ok(pumps.list_runs(store, args.asset, args.since, args.until))


def pump_efficiency(store: Store, args: argparse.Namespace) -> Result:
    result = pumps.pump_efficiency(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or bool(result["short_cycling_pumps"]))


def pump_duty_balance(store: Store, args: argparse.Namespace) -> Result:
    result = pumps.duty_balance(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or not result["balanced"])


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


def generator_tests(store: Store, args: argparse.Namespace) -> Result:
    return ok(generators.list_tests(store, args.asset, failures_only=args.failures_only))


def generator_compliance(store: Store, args: argparse.Namespace) -> Result:
    result = generators.generator_compliance(store, args.plant, args.as_of)
    return negative_if(result, result["partial"] or bool(result["non_compliant"]))


def vibration_record(store: Store, args: argparse.Namespace) -> Result:
    result = vibration.record_reading(
        store,
        args.actor,
        args.code,
        args.asset,
        args.on_date,
        args.velocity_mm_s,
        bearing_temperature_c=args.bearing_temperature_c,
        note=args.note,
    )
    return negative_if(result, result["zone"] in ("unsatisfactory", "unacceptable"))


def vibration_readings(store: Store, args: argparse.Namespace) -> Result:
    return ok(vibration.list_readings(store, args.asset))


def vibration_summary(store: Store, args: argparse.Namespace) -> Result:
    result = vibration.vibration_summary(store, args.plant)
    return negative_if(
        result,
        result["partial"]
        or bool(result["unsatisfactory_or_worse"] or result["doubled"] or result["bearing_hot"]),
    )


def permit_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        compliance.create_permit(
            store,
            args.actor,
            args.code,
            args.plant,
            args.authority,
            args.issued_on,
            args.expires_on,
        )
    )


def permit_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(compliance.list_permits(store, args.plant, args.status))


def permit_status(store: Store, args: argparse.Namespace) -> Result:
    return ok(compliance.set_permit_status(store, args.actor, args.code, args.status))


def permit_limit_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        compliance.add_permit_limit(
            store,
            args.actor,
            args.permit,
            args.parameter,
            args.limit_value,
            args.unit,
            args.averaging,
        )
    )


def permit_limits(store: Store, args: argparse.Namespace) -> Result:
    return ok(compliance.list_permit_limits(store, args.permit))


def permit_renewal_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        renewals.create_renewal(
            store, args.actor, args.code, args.permit, args.requested_expires_on
        )
    )


def permit_renewals(store: Store, args: argparse.Namespace) -> Result:
    return ok(renewals.list_renewals(store, args.permit, args.status))


def permit_renewal_transition(store: Store, args: argparse.Namespace) -> Result:
    result = renewals.transition_renewal(
        store, args.actor, args.code, args.status, on_date=args.on_date, note=args.note
    )
    return negative_if(result, result["status"] == "rejected")


def permit_expiring(store: Store, args: argparse.Namespace) -> Result:
    rows = renewals.permits_expiring(store, args.within_days, as_of=args.as_of)
    return negative_if(rows, any(row["open_renewal"] is None for row in rows))


def permit_renewal_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = renewal_forecast.renewal_forecast(
        store,
        args.as_of,
        lead_days=args.lead_days,
        buffer_days=args.buffer_days,
        horizon_days=args.horizon_days,
    )
    return negative_if(result, result["urgent"] > 0)


def permit_renewal_worklist(store: Store, args: argparse.Namespace) -> Result:
    result = renewal_forecast.renewal_worklist(
        store,
        args.as_of,
        lead_days=args.lead_days,
        buffer_days=args.buffer_days,
        within_days=args.within_days,
    )
    return negative_if(result, result["not_started_count"] > 0)


def permit_statistics(store: Store, args: argparse.Namespace) -> Result:
    result = compliance_stats.compliance_statistics(
        store,
        args.code,
        args.parameter,
        percentile_standard=args.percentile,
        rolling_window=args.rolling_window,
        since=args.since,
        until=args.until,
    )
    return negative_if(
        result,
        result["partial"]
        or result["percentile_compliant"] is False
        or result["rolling_breaches"] > 0,
    )


def sample_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        compliance.create_sample(
            store,
            args.actor,
            args.code,
            args.plant,
            args.point,
            args.sampled_at,
            args.sampler,
            unit_code=args.unit,
        )
    )


def sample_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(compliance.list_samples(store, args.plant, args.point, args.limit))


def result_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        compliance.add_result(
            store, args.actor, args.sample, args.parameter, args.value, args.unit, args.method
        )
    )


def result_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(compliance.list_results(store, args.sample))


def sample_custody(store: Store, args: argparse.Namespace) -> Result:
    result = sampling.record_custody(
        store,
        args.actor,
        args.sample,
        args.handed_from,
        args.handed_to,
        args.at,
        condition=args.condition,
        seal_code=args.seal_code,
        note=args.note,
    )
    return negative_if(result, result["condition"] not in ("sealed", "intact"))


def sample_custody_chain(store: Store, args: argparse.Namespace) -> Result:
    result = sampling.custody_chain(store, args.sample)
    return negative_if(result, not result["intact"])


def qa_add(store: Store, args: argparse.Namespace) -> Result:
    result = lab_qa.record_check(
        store,
        args.actor,
        args.code,
        args.plant,
        args.parameter,
        args.kind,
        args.checked_on,
        args.expected,
        args.measured,
        analyst=args.analyst,
        note=args.note,
    )
    return negative_if(result, not result["passed"])


def qa_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        lab_qa.list_checks(
            store, args.plant, args.kind, args.parameter, failures_only=args.failures_only
        )
    )


def qa_summary(store: Store, args: argparse.Namespace) -> Result:
    result = lab_qa.qa_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or result["failed"] > 0)


def schedule_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        sampling.create_schedule(
            store,
            args.actor,
            args.code,
            args.plant,
            args.point,
            args.parameter,
            args.frequency_days,
            args.starts_on,
        )
    )


def schedule_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.list_schedules(store, args.plant, args.active_only))


def schedule_due(store: Store, args: argparse.Namespace) -> Result:
    rows = sampling.schedules_due(store, args.as_of)
    return negative_if(rows, bool(rows))


def schedule_complete(store: Store, args: argparse.Namespace) -> Result:
    result = sampling.complete_schedule(store, args.actor, args.code, args.sample)
    return negative_if(result, result["was_overdue_days"] > 0)


def schedule_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, False))


def schedule_activate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, True))


def compliance_check(store: Store, args: argparse.Namespace) -> Result:
    result = compliance.compliance_check(store, args.plant, since=args.since, until=args.until)
    return negative_if(result, not bool(result["compliant"]))


def removal(store: Store, args: argparse.Namespace) -> Result:
    result = compliance.removal_efficiency(store, args.plant, args.parameter, on_date=args.on_date)
    return negative_if(result, result["removal_pct"] is None)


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


def chemical_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(chemicals.list_chemicals(store))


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


def bund_inspections(store: Store, args: argparse.Namespace) -> Result:
    return ok(bunds.list_inspections(store, args.chemical))


def bund_summary(store: Store, args: argparse.Namespace) -> Result:
    result = bunds.bund_summary(store, args.as_of)
    return negative_if(result, result["partial"] or bool(result["failed"] or result["overdue"]))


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


def delivery_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        deliveries.list_deliveries(
            store, args.chemical, args.supplier, rejected_only=args.rejected_only
        )
    )


def delivery_summary(store: Store, args: argparse.Namespace) -> Result:
    result = deliveries.delivery_summary(store, args.chemical, args.since, args.until)
    return negative_if(result, result["partial"] or result["rejected"] > 0)


def stock_receive(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        chemicals.receive_stock(
            store, args.actor, args.plant, args.chemical, args.quantity, args.note
        )
    )


def stock_dose(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        chemicals.dose_chemical(
            store, args.actor, args.plant, args.chemical, args.quantity, args.note
        )
    )


def stock_adjust(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        chemicals.adjust_stock(
            store, args.actor, args.plant, args.chemical, args.delta, args.reason, args.note
        )
    )


def stock_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(chemicals.list_stock(store, args.plant))


def stock_reorder(store: Store, args: argparse.Namespace) -> Result:
    rows = chemicals.reorder_alerts(store, args.plant)
    return negative_if(rows, bool(rows))


def stock_movements(store: Store, args: argparse.Namespace) -> Result:
    return ok(chemicals.list_movements(store, args.plant, args.limit))


def dosing_target(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        dosing.set_dosing_target(
            store, args.actor, args.plant, args.chemical, args.target_mg_per_l, args.tolerance_pct
        )
    )


def dosing_check(store: Store, args: argparse.Namespace) -> Result:
    result = dosing.dosing_check(store, args.plant, args.chemical, args.since, args.until)
    return negative_if(result, bool(result["breach_days"] or result["unassessed_days"]))


def stock_forecast(store: Store, args: argparse.Namespace) -> Result:
    result = forecast.chemical_forecast(
        store,
        args.plant,
        args.chemical,
        window_days=args.window_days,
        horizon_days=args.horizon_days,
        safety_pct=args.safety_pct,
        lead_time_days=args.lead_time_days,
    )
    return negative_if(result, result["reorder_now"] or result["partial"])


def stock_forecast_all(store: Store, args: argparse.Namespace) -> Result:
    result = forecast.plant_forecast(
        store, args.plant, window_days=args.window_days, horizon_days=args.horizon_days
    )
    return negative_if(result, bool(result["urgent"] or result["unforecastable"]))


def alarm_raise(store: Store, args: argparse.Namespace) -> Result:
    result = alarms.raise_alarm(
        store,
        args.actor,
        args.code,
        args.plant,
        args.source,
        severity=args.severity,
        message=args.message,
        asset_code=args.asset,
        raised_at=args.raised_at,
    )
    return negative_if(result, result["severity"] in ("high", "critical"))


def alarm_list(store: Store, args: argparse.Namespace) -> Result:
    rows = alarms.list_alarms(store, args.plant, args.status, args.severity)
    return negative_if(rows, any(row["status"] == "active" for row in rows))


def alarm_acknowledge(store: Store, args: argparse.Namespace) -> Result:
    return ok(alarms.acknowledge_alarm(store, args.actor, args.code, args.at))


def alarm_shelve(store: Store, args: argparse.Namespace) -> Result:
    return ok(alarms.shelve_alarm(store, args.actor, args.code, args.hours, args.at))


def alarm_clear(store: Store, args: argparse.Namespace) -> Result:
    return ok(alarms.clear_alarm(store, args.actor, args.code, args.at))


def alarm_summary(store: Store, args: argparse.Namespace) -> Result:
    result = alarms.alarm_summary(store, args.plant, args.as_of)
    return negative_if(result, bool(result["escalated"]))


def odour_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        odour.create_complaint(
            store,
            args.actor,
            args.code,
            args.plant,
            args.received_at,
            complainant=args.complainant,
            location=args.location,
            source=args.source,
            intensity=args.intensity,
            wind_direction=args.wind_direction,
            description=args.description,
        )
    )


def odour_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(odour.list_complaints(store, args.plant, args.status, args.source))


def odour_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        odour.transition_complaint(
            store, args.actor, args.code, args.status, at=args.at, resolution=args.resolution
        )
    )


def odour_summary(store: Store, args: argparse.Namespace) -> Result:
    result = odour.odour_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["open"] > 0 or result["partial"])


OPERATIONS_HANDLERS: dict[str, Handler] = {
    "init": init,
    "version": version,
    "health": health_check,
    "metrics": metrics_report,
    "data_quality": data_quality_report,
    "plant_add": plant_add,
    "plant_list": plant_list,
    "plant_show": plant_show,
    "plant_status": plant_status,
    "plant_capacity": plant_capacity,
    "unit_add": unit_add,
    "unit_list": unit_list,
    "unit_status": unit_status,
    "asset_add": asset_add,
    "asset_list": asset_list,
    "asset_show": asset_show,
    "asset_status": asset_status,
    "asset_service": asset_service,
    "asset_service_due": asset_service_due,
    "asset_financials": asset_financials,
    "asset_depreciation": asset_depreciation,
    "asset_forecast": asset_forecast,
    "asset_assess": asset_assess,
    "asset_condition": asset_condition,
    "condition_overview": condition_overview,
    "pump_record": pump_record,
    "pump_runs": pump_runs,
    "pump_efficiency": pump_efficiency,
    "pump_duty_balance": pump_duty_balance,
    "generator_test_add": generator_test_add,
    "generator_tests": generator_tests,
    "generator_compliance": generator_compliance,
    "vibration_record": vibration_record,
    "vibration_readings": vibration_readings,
    "vibration_summary": vibration_summary,
    "permit_add": permit_add,
    "permit_list": permit_list,
    "permit_status": permit_status,
    "permit_limit_add": permit_limit_add,
    "permit_limits": permit_limits,
    "permit_renewal_add": permit_renewal_add,
    "permit_renewals": permit_renewals,
    "permit_renewal_transition": permit_renewal_transition,
    "permit_expiring": permit_expiring,
    "permit_renewal_forecast": permit_renewal_forecast,
    "permit_renewal_worklist": permit_renewal_worklist,
    "permit_statistics": permit_statistics,
    "sample_add": sample_add,
    "sample_list": sample_list,
    "result_add": result_add,
    "result_list": result_list,
    "sample_custody": sample_custody,
    "sample_custody_chain": sample_custody_chain,
    "qa_add": qa_add,
    "qa_list": qa_list,
    "qa_summary": qa_summary,
    "schedule_add": schedule_add,
    "schedule_list": schedule_list,
    "schedule_due": schedule_due,
    "schedule_complete": schedule_complete,
    "schedule_deactivate": schedule_deactivate,
    "schedule_activate": schedule_activate,
    "compliance_check": compliance_check,
    "removal": removal,
    "chemical_add": chemical_add,
    "chemical_list": chemical_list,
    "bund_inspect": bund_inspect,
    "bund_inspections": bund_inspections,
    "bund_summary": bund_summary,
    "delivery_record": delivery_record,
    "delivery_list": delivery_list,
    "delivery_summary": delivery_summary,
    "stock_receive": stock_receive,
    "stock_dose": stock_dose,
    "stock_adjust": stock_adjust,
    "stock_list": stock_list,
    "stock_reorder": stock_reorder,
    "stock_movements": stock_movements,
    "dosing_target": dosing_target,
    "dosing_check": dosing_check,
    "stock_forecast": stock_forecast,
    "stock_forecast_all": stock_forecast_all,
    "alarm_raise": alarm_raise,
    "alarm_list": alarm_list,
    "alarm_acknowledge": alarm_acknowledge,
    "alarm_shelve": alarm_shelve,
    "alarm_clear": alarm_clear,
    "alarm_summary": alarm_summary,
    "odour_add": odour_add,
    "odour_list": odour_list,
    "odour_transition": odour_transition,
    "odour_summary": odour_summary,
}
