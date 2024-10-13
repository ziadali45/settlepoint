"""Argument definitions for valorisation and effluent reuse tiers."""

from __future__ import annotations

from typing import Any

from settlepoint import reuse_incidents, reuse_quality, reuse_tiers, specs, valorisation
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def _period_args(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _window_args(cmd: Any) -> None:
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def _status_leaf(
    leaf: Leaf, g: Any, name: str, handler: str, help_text: str, statuses: tuple[str, ...]
) -> Any:
    cmd = code_leaf(leaf, g, name, handler, help_text)
    status_arg(cmd, statuses)
    return cmd


def _typed_args(cmd: Any, arg_specs: tuple[tuple[str, dict[str, Any]], ...]) -> None:
    for flag, options in arg_specs:
        cmd.add_argument(flag, **options)


def _report_args(leaf: Leaf, g: Any, prefix: str, summary_help: str, compare_help: str) -> None:
    cmd = leaf(g, "summary", f"{prefix}_summary", summary_help)
    plant_arg(cmd, required=True)
    _period_args(cmd)
    cmd = leaf(g, "trend", f"{prefix}_trend", "monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{prefix}_compare", compare_help)
    _period_args(cmd)


def register_valorisation(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("valorisation", "washed grit and screenings valorisation")
    cmd = code_leaf(leaf, g, "outlet-add", "valorisation_outlet_add", "register an outlet")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--route", required=True, choices=valorisation.ROUTES)
    _typed_args(
        cmd,
        (
            ("--distance-km", {"type": float, "default": 0.0}),
            ("--monthly-capacity-tonnes", {"type": float, "required": True}),
            ("--max-organic-pct", {"type": float, "default": 100.0}),
            ("--max-contamination-pct", {"type": float, "default": 100.0}),
            ("--max-moisture-pct", {"type": float, "default": 100.0}),
            ("--revenue-per-tonne", {"default": "0"}),
            ("--gate-fee-per-tonne", {"default": "0"}),
            ("--haul-per-tonne-km", {"default": "0"}),
            ("--avoided-landfill-per-tonne", {"default": "0"}),
        ),
    )
    cmd.add_argument("--contract-start")
    cmd.add_argument("--contract-end")
    cmd = leaf(g, "outlet-list", "valorisation_outlet_list", "list outlets")
    plant_arg(cmd)
    status_filter(cmd, valorisation.OUTLET_STATUSES)
    cmd.add_argument("--route", choices=valorisation.ROUTES)
    code_leaf(leaf, g, "outlet-show", "valorisation_outlet_show", "show an outlet")
    _status_leaf(
        leaf,
        g,
        "outlet-status",
        "valorisation_outlet_status",
        "change outlet status",
        valorisation.OUTLET_STATUSES,
    )
    cmd = code_leaf(leaf, g, "batch-add", "valorisation_batch_add", "record a washed batch")
    plant_arg(cmd, required=True)
    cmd.add_argument("--material", required=True, choices=valorisation.MATERIALS)
    cmd.add_argument("--produced-on", required=True)
    _typed_args(
        cmd,
        tuple(
            (flag, {"type": float, "required": True})
            for flag in (
                "--inlet-wet-tonnes",
                "--washed-product-tonnes",
                "--rejects-tonnes",
                "--moisture-pct",
                "--organic-pct",
                "--contamination-pct",
            )
        ),
    )
    cmd.add_argument("--grit-unit")
    cmd = leaf(g, "batch-list", "valorisation_batch_list", "list batches")
    plant_arg(cmd)
    cmd.add_argument("--material", choices=valorisation.MATERIALS)
    status_filter(cmd, valorisation.BATCH_STATUSES)
    _window_args(cmd)
    code_leaf(leaf, g, "batch-show", "valorisation_batch_show", "show a batch")
    _status_leaf(
        leaf,
        g,
        "batch-status",
        "valorisation_batch_status",
        "change batch status",
        valorisation.BATCH_STATUSES,
    )
    cmd = leaf(g, "route-check", "valorisation_route_check", "batch eligibility at an outlet")
    cmd.add_argument("--batch", required=True)
    cmd.add_argument("--outlet", required=True)
    cmd = code_leaf(leaf, g, "dispatch-add", "valorisation_dispatch_add", "dispatch product")
    cmd.add_argument("--batch", required=True)
    cmd.add_argument("--outlet", required=True)
    cmd.add_argument("--dispatched-on", required=True)
    cmd.add_argument("--wet-tonnes", type=float, required=True)
    cmd.add_argument("--outcome", choices=valorisation.DISPATCH_STATUSES, default="accepted")
    cmd = leaf(g, "dispatches", "valorisation_dispatches", "list dispatches")
    plant_arg(cmd)
    cmd.add_argument("--batch")
    cmd.add_argument("--outlet")
    status_filter(cmd, valorisation.DISPATCH_STATUSES)
    _window_args(cmd)
    _report_args(leaf, g, "valorisation", "diversion and net value", "rank plants by diversion")


def register_reuse(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("reuse", "effluent reuse quality tiers and schemes")
    cmd = code_leaf(leaf, g, "tier-add", "reuse_tier_add", "register a quality tier")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--use-kind", required=True, choices=reuse_tiers.USE_KINDS)
    cmd.add_argument("--quality-rank", type=int, required=True)
    cmd = code_leaf(leaf, g, "tier-limit", "reuse_tier_limit", "set a tier parameter limit")
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--limit-value", type=float, required=True)
    cmd.add_argument("--comparator", choices=reuse_tiers.COMPARATORS, default="max")
    cmd = leaf(g, "tier-list", "reuse_tier_list", "list quality tiers")
    plant_arg(cmd)
    cmd.add_argument("--use-kind", choices=reuse_tiers.USE_KINDS)
    status_filter(cmd, reuse_tiers.TIER_STATUSES)
    code_leaf(leaf, g, "tier-show", "reuse_tier_show", "show a quality tier")
    _status_leaf(
        leaf, g, "tier-status", "reuse_tier_status", "change tier status", reuse_tiers.TIER_STATUSES
    )
    cmd = code_leaf(leaf, g, "scheme-add", "reuse_scheme_add", "register a reuse scheme")
    plant_arg(cmd, required=True)
    cmd.add_argument("--tier", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--customer", required=True)
    cmd.add_argument("--contracted-demand-m3d", type=float, required=True)
    cmd.add_argument("--price-per-m3", default="0")
    cmd = leaf(g, "scheme-list", "reuse_scheme_list", "list reuse schemes")
    plant_arg(cmd)
    status_filter(cmd, reuse_tiers.SCHEME_STATUSES)
    cmd.add_argument("--use-kind", choices=reuse_tiers.USE_KINDS)
    code_leaf(leaf, g, "scheme-show", "reuse_scheme_show", "show a reuse scheme")
    cmd = _status_leaf(
        leaf,
        g,
        "scheme-status",
        "reuse_scheme_status",
        "change scheme status",
        reuse_tiers.SCHEME_STATUSES,
    )
    cmd.add_argument("--hold-reason", default="")
    cmd = code_leaf(leaf, g, "assess", "reuse_assess", "record a quality assessment")
    cmd.add_argument("--scheme", required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--supplied-m3", type=float, required=True)
    cmd.add_argument("--demand-m3", type=float)
    cmd.add_argument(
        "--result", action="append", required=True, help="measured parameter=value, repeatable"
    )
    cmd = leaf(g, "assessments", "reuse_assessments", "list quality assessments")
    cmd.add_argument("--scheme")
    cmd.add_argument("--verdict", choices=reuse_quality.VERDICTS)
    _window_args(cmd)
    cmd = code_leaf(leaf, g, "incident-add", "reuse_incident_add", "open a reuse incident")
    cmd.add_argument("--scheme", required=True)
    cmd.add_argument("--opened-on", required=True)
    cmd.add_argument("--severity", required=True, choices=specs.INCIDENT_SEVERITIES)
    cmd.add_argument("--kind", required=True, choices=reuse_incidents.INCIDENT_KINDS)
    cmd.add_argument("--description", required=True)
    cmd.add_argument("--hold", action="store_true", help="place the scheme on hold")
    cmd = leaf(g, "incidents", "reuse_incidents", "list reuse incidents")
    cmd.add_argument("--scheme")
    status_filter(cmd, reuse_incidents.INCIDENT_STATUSES)
    cmd = _status_leaf(
        leaf,
        g,
        "incident-status",
        "reuse_incident_status",
        "change incident status",
        reuse_incidents.INCIDENT_STATUSES,
    )
    cmd.add_argument("--closed-on")
    cmd.add_argument("--resolution", default="")
    cmd = leaf(g, "recommend", "reuse_recommend", "tier upgrade/downgrade advice")
    cmd.add_argument("--scheme", required=True)
    _report_args(leaf, g, "reuse", "compliance and supply summary", "rank plants by compliance")
