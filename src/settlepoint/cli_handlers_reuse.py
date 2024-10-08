"""Handlers for valorisation and effluent reuse commands."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from settlepoint import (
    reuse_incidents,
    reuse_quality,
    reuse_reports,
    reuse_tiers,
    valorisation,
    valorisation_batches,
    valorisation_reports,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.errors import invalid
from settlepoint.store import Store


def _assess(store: Store, args: argparse.Namespace) -> Result:
    results: dict[str, float] = {}
    for entry in args.result:
        parameter, separator, raw_value = str(entry).partition("=")
        if not separator or not parameter.strip():
            raise invalid("result", "must be parameter=value")
        try:
            value = float(raw_value)
        except ValueError:
            raise invalid("result", f"{parameter.strip()} value must be a number") from None
        if parameter.strip() in results:
            raise invalid("result", f"duplicate parameter {parameter.strip()}")
        results[parameter.strip()] = value
    payload = reuse_quality.record_assessment(
        store,
        args.actor,
        args.code,
        args.scheme,
        args.assessed_on,
        args.supplied_m3,
        results,
        assessment_demand_m3=args.demand_m3,
    )
    return negative_if(payload, bool(payload["problems"]))


def _status_handler(setter: Callable[..., Any], negative_statuses: tuple[str, ...]) -> Handler:
    return call_negative(
        setter, lambda result: result["status"] in negative_statuses, "actor", "code", "status"
    )


def _report_handlers(
    prefix: str,
    summary_fn: Callable[..., Any],
    trend_fn: Callable[..., Any],
    compare_fn: Callable[..., Any],
    summary_negative: Callable[[Any], bool],
) -> dict[str, Handler]:
    return {
        f"{prefix}_summary": call_negative(summary_fn, summary_negative, "plant", "since", "until"),
        f"{prefix}_trend": call_negative(trend_fn, "partial", "plant"),
        f"{prefix}_compare": call_negative(compare_fn, "partial", "since", "until"),
    }


REUSE_HANDLERS: dict[str, Handler] = {
    "valorisation_outlet_add": call(
        valorisation.create_outlet,
        "actor",
        "code",
        "plant",
        "name",
        "route",
        outlet_distance_km="distance_km",
        outlet_monthly_capacity_tonnes="monthly_capacity_tonnes",
        outlet_max_organic_pct="max_organic_pct",
        outlet_max_contamination_pct="max_contamination_pct",
        outlet_max_moisture_pct="max_moisture_pct",
        outlet_revenue_per_tonne="revenue_per_tonne",
        outlet_gate_fee_per_tonne="gate_fee_per_tonne",
        outlet_haul_per_tonne_km="haul_per_tonne_km",
        outlet_avoided_landfill_per_tonne="avoided_landfill_per_tonne",
        outlet_contract_start="contract_start",
        outlet_contract_end="contract_end",
    ),
    "valorisation_outlet_list": call(valorisation.list_outlets, "plant", "status", "route"),
    "valorisation_outlet_show": call(valorisation.get_outlet, "code"),
    "valorisation_outlet_status": _status_handler(valorisation.set_outlet_status, ("closed",)),
    "valorisation_batch_add": call_negative(
        valorisation_batches.create_batch,
        lambda r: r["grade"] == "reject",
        "actor",
        "code",
        "plant",
        "material",
        "produced_on",
        "inlet_wet_tonnes",
        "washed_product_tonnes",
        "rejects_tonnes",
        "moisture_pct",
        "organic_pct",
        "contamination_pct",
        batch_grit_unit_code="grit_unit",
    ),
    "valorisation_batch_list": call(
        valorisation_batches.list_batches, "plant", "material", "status", "since", "until"
    ),
    "valorisation_batch_show": call(valorisation_batches.get_batch, "code"),
    "valorisation_batch_status": _status_handler(
        valorisation_batches.set_batch_status, ("quarantined", "rejected")
    ),
    "valorisation_route_check": call_negative(
        valorisation.check_route, lambda r: not r["eligible"], "batch", "outlet"
    ),
    "valorisation_dispatch_add": call_negative(
        valorisation_batches.record_dispatch,
        lambda r: r["status"] == "rejected",
        "actor",
        "code",
        "batch",
        "outlet",
        "dispatched_on",
        "wet_tonnes",
        dispatch_outcome="outcome",
    ),
    "valorisation_dispatches": call(
        valorisation_reports.list_dispatches, "plant", "batch", "outlet", "status", "since", "until"
    ),
    **_report_handlers(
        "valorisation",
        valorisation_reports.valorisation_summary,
        valorisation_reports.valorisation_trend,
        valorisation_reports.compare_valorisation,
        lambda result: result["partial"] or bool(result["rejected_loads"]),
    ),
    "reuse_tier_add": call(
        reuse_tiers.create_tier, "actor", "code", "plant", "name", "use_kind", "quality_rank"
    ),
    "reuse_tier_limit": call(
        reuse_tiers.set_tier_limit,
        "actor",
        "code",
        "parameter",
        "limit_value",
        limit_comparator="comparator",
    ),
    "reuse_tier_list": call(reuse_tiers.list_tiers, "plant", "use_kind", "status"),
    "reuse_tier_show": call(reuse_tiers.get_tier, "code"),
    "reuse_tier_status": _status_handler(reuse_tiers.set_tier_status, ("retired",)),
    "reuse_scheme_add": call(
        reuse_tiers.create_scheme,
        "actor",
        "code",
        "plant",
        "tier",
        "name",
        "customer",
        "contracted_demand_m3d",
        scheme_price_per_m3="price_per_m3",
    ),
    "reuse_scheme_list": call(reuse_tiers.list_schemes, "plant", "status", "use_kind"),
    "reuse_scheme_show": call(reuse_tiers.get_scheme, "code"),
    "reuse_scheme_status": call_negative(
        reuse_tiers.set_scheme_status,
        lambda r: r["status"] == "on_hold",
        "actor",
        "code",
        "status",
        hold_reason="hold_reason",
    ),
    "reuse_assess": _assess,
    "reuse_assessments": call(
        reuse_quality.list_assessments, "scheme", "verdict", "since", "until"
    ),
    "reuse_incident_add": call_negative(
        reuse_incidents.create_incident,
        lambda r: True,
        "actor",
        "code",
        "scheme",
        "opened_on",
        "severity",
        "kind",
        "description",
        incident_hold_scheme="hold",
    ),
    "reuse_incidents": call(reuse_incidents.list_incidents, "scheme", "status"),
    "reuse_incident_status": call(
        reuse_incidents.set_incident_status,
        "actor",
        "code",
        "status",
        incident_closed_on="closed_on",
        incident_resolution="resolution",
    ),
    "reuse_recommend": call_negative(
        reuse_reports.recommend_tier,
        lambda r: r["action"] in ("downgrade", "hold_and_investigate", "assess_first"),
        "scheme",
    ),
    **_report_handlers(
        "reuse",
        reuse_reports.reuse_summary,
        reuse_reports.reuse_trend,
        reuse_reports.compare_reuse,
        lambda result: (
            result["partial"]
            or bool(result["noncompliant_assessments"] or result["on_hold_schemes"])
        ),
    ),
}
