"""Argument definitions for sediment management and DBP monitoring."""

from __future__ import annotations

from typing import Any

from settlepoint import cleansing_packages, sediment_mgmt
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, status_filter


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
