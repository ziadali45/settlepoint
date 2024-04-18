"""Argument definitions for solids-handling commands.

Sludge age, thickening, grit and return-liquor commands register
here; ``cli_parser_process`` calls each group at its place in
the overall process command order.
"""

from __future__ import annotations

from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg


def register_sludge_age(leaf: Leaf, group: Group) -> None:
    g = group("sludge-age", "sludge age, MLSS and wasting control")
    cmd = leaf(g, "record", "sludge_age_record", "record a sludge age day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--basin-volume-m3", type=float, required=True)
    cmd.add_argument("--mlss-mg-l", type=float, required=True)
    cmd.add_argument("--waste-flow-m3d", type=float, required=True)
    cmd.add_argument("--effluent-flow-m3d", type=float, required=True)
    cmd.add_argument("--mlvss-mg-l", type=float)
    cmd.add_argument("--waste-solids-mg-l", type=float)
    cmd.add_argument("--effluent-tss-mg-l", type=float)
    cmd.add_argument("--influent-bod-kg", type=float)
    cmd.add_argument("--ras-flow-m3d", type=float)
    cmd.add_argument("--ras-solids-mg-l", type=float)
    cmd.add_argument("--svi-ml-g", type=float)
    cmd.add_argument("--temperature-c", type=float, default=15.0)
    cmd = leaf(g, "readings", "sludge_age_readings", "list sludge age days")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "sludge_age_summary", "mean SRT and problem days")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "trend", "sludge_age_trend", "monthly SRT and MLSS")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "wasting-plan", "sludge_age_wasting_plan", "waste flow for target SRT")
    plant_arg(cmd, required=True)
    cmd.add_argument("--target-srt-days", type=float, required=True)
    cmd = leaf(g, "compare", "sludge_age_compare", "rank plants by mean SRT")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def register_thickener(leaf: Leaf, group: Group) -> None:
    g = group("thickener", "sludge thickening")
    cmd = code_leaf(leaf, g, "add", "thickener_add", "add a thickener")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", default="gravity")
    cmd.add_argument("--surface-area-m2", type=float)
    cmd.add_argument("--max-solids-loading-kg-m2-d", type=float)
    cmd.add_argument("--target-thickened-pct", type=float, default=5.0)
    cmd = leaf(g, "list", "thickener_list", "list thickeners")
    plant_arg(cmd)
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "thickener_show", "show a thickener")
    cmd = code_leaf(leaf, g, "status", "thickener_status", "change thickener status")
    cmd.add_argument("status")
    cmd = code_leaf(leaf, g, "record", "thickener_record", "record a thickener day")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--feed-flow-m3d", type=float, required=True)
    cmd.add_argument("--feed-solids-pct", type=float, required=True)
    cmd.add_argument("--thickened-flow-m3d", type=float)
    cmd.add_argument("--thickened-solids-pct", type=float)
    cmd.add_argument("--supernatant-tss-mg-l", type=float)
    cmd.add_argument("--polymer-kg", type=float, default=0.0)
    cmd.add_argument("--run-hours", type=float)
    cmd = code_leaf(leaf, g, "readings", "thickener_readings", "list thickener days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "summary", "thickener_summary", "capture and polymer use")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    code_leaf(leaf, g, "trend", "thickener_trend", "monthly thickening performance")
