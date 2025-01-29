"""Handlers for lab capacity and analytical method commands."""

from __future__ import annotations

from settlepoint import lab_capacity, lab_capacity_plan
from settlepoint.cli_support import Handler, call, call_negative

LAB_HANDLERS: dict[str, Handler] = {
    "lab_capacity_resource_add": call(
        lab_capacity.create_resource,
        "actor",
        "code",
        "plant",
        resource_name="name",
        resource_kind="kind",
        resource_method_group="method_group",
        resource_daily_capacity="daily_capacity",
    ),
    "lab_capacity_resource_list": call(
        lab_capacity.list_resources, "plant", "method_group", "status"
    ),
    "lab_capacity_resource_show": call(lab_capacity.get_resource, "code"),
    "lab_capacity_resource_status": call_negative(
        lab_capacity.set_resource_status,
        lambda r: r["status"] != "active",
        "actor",
        "code",
        "status",
    ),
    "lab_capacity_analyst_add": call(
        lab_capacity.create_analyst,
        "actor",
        "code",
        "plant",
        analyst_name="name",
        analyst_daily_capacity="daily_capacity",
        analyst_overtime_per_hour="overtime_per_hour",
    ),
    "lab_capacity_analyst_list": call(lab_capacity.list_analysts, "plant", "status"),
    "lab_capacity_analyst_skill": call(
        lab_capacity.set_analyst_skill,
        "actor",
        "analyst",
        skill_method_group="method_group",
        skill_proficiency="proficiency",
        skill_certified_on="certified_on",
        skill_expires_on="expires_on",
    ),
    "lab_capacity_shift_add": call(
        lab_capacity.record_shift,
        "actor",
        "code",
        "analyst",
        "shift_date",
        "shift_name",
        shift_hours="hours",
        shift_status="status",
    ),
    "lab_capacity_day_record": call_negative(
        lab_capacity.record_capacity_day,
        lambda r: int(r["backlog_samples"]) > 0,
        "actor",
        "code",
        "plant",
        day_method_group="method_group",
        day="day",
        demand_samples="demand_samples",
        completed_samples="completed_samples",
        backlog_samples="backlog_samples",
        day_overtime="overtime_cost",
        outsourced_samples="outsourced_samples",
        day_outsource_cost="outsource_cost",
    ),
    "lab_capacity_forecast": call_negative(
        lab_capacity_plan.forecast_demand,
        lambda r: r["partial"] or int(r["excess_samples"]) > 0,
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_utilisation": call_negative(
        lab_capacity_plan.utilisation,
        lambda r: r["partial"] or bool(r["over_capacity_groups"]),
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_backlog": call_negative(
        lab_capacity_plan.backlog_ageing, lambda r: int(r["overdue"]) > 0, "plant", "as_of"
    ),
    "lab_capacity_cost_compare": call_negative(
        lab_capacity_plan.cost_compare,
        lambda r: int(r["excess_samples"]) > 0,
        "plant",
        "since",
        "until",
        "overtime_per_sample",
        "outsource_per_sample",
        overtime_samples_per_hour="overtime_samples_per_hour",
    ),
    "lab_capacity_what_if": call_negative(
        lab_capacity_plan.what_if,
        lambda r: int(r["excess_after"]) > 0,
        "plant",
        "since",
        "until",
        "method_group",
        add_resource_capacity="add_resource_capacity",
        add_analyst_capacity="add_analyst_capacity",
        outsource_per_sample="outsource_per_sample",
    ),
    "lab_capacity_summary": call_negative(
        lab_capacity_plan.capacity_summary,
        lambda r: r["partial"] or int(r["backlog_samples"]) > 0,
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_trend": call_negative(lab_capacity_plan.capacity_trend, "partial", "plant"),
    "lab_capacity_compare": call_negative(
        lab_capacity_plan.compare_capacity, "partial", "since", "until"
    ),
}
