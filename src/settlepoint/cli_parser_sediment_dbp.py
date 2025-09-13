"""Argument definitions for sediment management and DBP monitoring."""

from __future__ import annotations

from typing import Any

from settlepoint import cleansing_packages, dbp, sediment_mgmt
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _catchment(cmd: Any, *, required: bool = False) -> None:
    cmd.add_argument("--catchment", required=required)


def _period(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def register_sediment(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("sediment", "sewer sediment surveys and cleansing")
    cmd = code_leaf(leaf, g, "campaign-add", "sediment_campaign_add", "open a survey campaign")
    _catchment(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--starts-on", required=True)
    cmd.add_argument("--ends-on", required=True)
    cmd.add_argument("--method", required=True, choices=sediment_mgmt.CAMPAIGN_METHODS)
    cmd.add_argument("--target-pipes", type=int, required=True)
    cmd = leaf(g, "campaign-list", "sediment_campaign_list", "list survey campaigns")
    _catchment(cmd)
    status_filter(cmd, sediment_mgmt.CAMPAIGN_STATUSES)
    code_leaf(leaf, g, "campaign-show", "sediment_campaign_show", "show a survey campaign")
    cmd = code_leaf(
        leaf, g, "campaign-status", "sediment_campaign_status", "change campaign status"
    )
    cmd.add_argument("status", choices=sediment_mgmt.CAMPAIGN_STATUSES)
    cmd = code_leaf(leaf, g, "survey-add", "sediment_survey_add", "record a pipe survey")
    cmd.add_argument("--campaign", required=True)
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--surveyed-on", required=True)
    cmd.add_argument("--depth-mm", type=float, required=True)
    cmd.add_argument("--grade", type=int, required=True)
    cmd.add_argument("--surveyed-length-m", type=float, required=True)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "accumulation", "sediment_accumulation", "accumulation rate per pipe")
    _catchment(cmd, required=True)
    cmd.add_argument("--as-of")
    cmd = leaf(g, "prioritise", "sediment_prioritise", "rank pipes for cleansing")
    _catchment(cmd, required=True)
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "package-add", "sediment_package_add", "open a cleansing package")
    _catchment(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--planned-on", required=True)
    cmd.add_argument("--method", required=True, choices=cleansing_packages.PACKAGE_METHODS)
    cmd.add_argument("--estimated-cost", default="0")
    cmd.add_argument("--crew-hours", type=float, default=0.0)
    cmd = leaf(g, "package-item-add", "sediment_package_item_add", "add a pipe to a package")
    cmd.add_argument("--package", required=True)
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--sequence", type=int, required=True)
    code_leaf(leaf, g, "package-show", "sediment_package_show", "show a cleansing package")
    cmd = leaf(g, "package-list", "sediment_package_list", "list cleansing packages")
    _catchment(cmd)
    status_filter(cmd, cleansing_packages.PACKAGE_STATUSES)
    cmd = code_leaf(leaf, g, "package-status", "sediment_package_status", "change package status")
    cmd.add_argument("status", choices=cleansing_packages.PACKAGE_STATUSES)
    cmd = leaf(g, "verify", "sediment_verify", "verify a cleansed pipe")
    cmd.add_argument("--package", required=True)
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--verified-on", required=True)
    cmd.add_argument("--after-depth-mm", type=float, required=True)
    cmd.add_argument("--removed-kg", type=float, required=True)
    cmd = leaf(g, "summary", "sediment_summary", "survey and cleansing summary")
    _catchment(cmd, required=True)
    _period(cmd)
    cmd = leaf(g, "trend", "sediment_trend", "monthly survey trend")
    _catchment(cmd, required=True)
    cmd = leaf(g, "compare", "sediment_compare", "rank catchments by bore loss")
    _period(cmd)
    cmd = leaf(g, "watchlist", "sediment_watchlist", "pipes needing cleansing attention")
    _catchment(cmd)
    cmd.add_argument("--as-of")


def register_dbp(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("dbp", "disinfection byproduct monitoring")
    cmd = code_leaf(leaf, g, "location-add", "dbp_location_add", "register a sampling location")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=dbp.LOCATION_KINDS)
    cmd.add_argument("--interval-days", type=int, required=True)
    cmd = leaf(g, "location-list", "dbp_location_list", "list sampling locations")
    plant_arg(cmd)
    status_filter(cmd, dbp.LOCATION_STATUSES)
    cmd = code_leaf(leaf, g, "location-status", "dbp_location_status", "change location status")
    cmd.add_argument("status", choices=dbp.LOCATION_STATUSES)
    cmd = code_leaf(leaf, g, "result-add", "dbp_result_add", "record a THM/HAA result")
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--sampled-on", required=True)
    for species in (*dbp.THM_SPECIES, *dbp.HAA_SPECIES):
        cmd.add_argument(
            f"--{species.removesuffix('_ug_l').replace('_', '-')}", type=float, required=True
        )
    cmd.add_argument("--dose-mg-l", type=float, required=True)
    cmd.add_argument("--residual-mg-l", type=float, required=True)
    cmd.add_argument("--toc-mg-l", type=float, required=True)
    cmd.add_argument("--temperature-c", type=float, default=20.0)
    cmd.add_argument("--ph", type=float, default=7.5)
    cmd = leaf(g, "result-list", "dbp_result_list", "list THM/HAA results")
    cmd.add_argument("--location")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "lraa", "dbp_lraa", "locational running annual average")
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--as-of")
    cmd = leaf(g, "formation", "dbp_formation", "formation drivers correlation")
    plant_arg(cmd, required=True)
    _period(cmd)
    cmd = code_leaf(
        leaf, g, "investigation-add", "dbp_investigation_add", "open an exceedance investigation"
    )
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--opened-on", required=True)
    cmd.add_argument("--trigger", required=True, choices=dbp.INVESTIGATION_TRIGGERS)
    cmd.add_argument("--owner", required=True)
    cmd = leaf(g, "investigation-list", "dbp_investigation_list", "list investigations")
    plant_arg(cmd)
    status_filter(cmd, dbp.INVESTIGATION_STATUSES)
    cmd = code_leaf(
        leaf, g, "investigation-status", "dbp_investigation_status", "move an investigation"
    )
    cmd.add_argument("status", choices=dbp.INVESTIGATION_STATUSES)
    cmd.add_argument("--resolution", default="")
    cmd.add_argument("--closed-on")
    cmd = leaf(g, "summary", "dbp_summary", "DBP levels and exceedances")
    plant_arg(cmd, required=True)
    _period(cmd)
    cmd = leaf(g, "trend", "dbp_trend", "monthly DBP trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", "dbp_compare", "rank plants by mean total THM")
    _period(cmd)
    cmd = leaf(g, "watchlist", "dbp_watchlist", "locations needing DBP attention")
    cmd.add_argument("--as-of")
