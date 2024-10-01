"""Handlers for valorisation and effluent reuse commands."""

from __future__ import annotations

from settlepoint import valorisation, valorisation_batches, valorisation_reports
from settlepoint.cli_support import Handler, call, call_negative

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
    "valorisation_outlet_status": call_negative(
        valorisation.set_outlet_status, lambda r: r["status"] == "closed", "actor", "code", "status"
    ),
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
    "valorisation_batch_status": call_negative(
        valorisation_batches.set_batch_status,
        lambda r: r["status"] in ("quarantined", "rejected"),
        "actor",
        "code",
        "status",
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
    "valorisation_summary": call_negative(
        valorisation_reports.valorisation_summary,
        lambda r: r["partial"] or bool(r["rejected_loads"]),
        "plant",
        "since",
        "until",
    ),
    "valorisation_trend": call_negative(
        valorisation_reports.valorisation_trend, "partial", "plant"
    ),
    "valorisation_compare": call_negative(
        valorisation_reports.compare_valorisation, "partial", "since", "until"
    ),
}
