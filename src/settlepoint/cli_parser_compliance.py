"""Argument definitions for permit and sampling compliance commands.

Permit, sample, sampling-schedule and compliance-check commands
register here; ``cli_parser`` calls each group at its place in
the overall operations command order.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

PERMIT = CommandGroup(
    "permit",
    "discharge permits",
    Command(
        "add",
        "permit_add",
        "add a permit",
        CODE,
        PLANT_REQUIRED,
        Arg("--authority", True),
        Arg("--issued-on", True),
        Arg("--expires-on", True),
    ),
    Command("list", "permit_list", "list permits", PLANT, Arg("--status", specs.PERMIT_STATUSES)),
    Command(
        "status",
        "permit_status",
        "change permit status",
        CODE,
        Arg("status", specs.PERMIT_STATUSES),
    ),
    Command(
        "limit-add",
        "permit_limit_add",
        "add a permit limit",
        "permit",
        Arg("parameter", specs.PARAMETERS),
        Arg("limit_value", float),
        "unit",
        Arg("--averaging", specs.AVERAGING_PERIODS, "daily"),
    ),
    Command("limits", "permit_limits", "list permit limits", "permit"),
    Command(
        "renewal-add",
        "permit_renewal_add",
        "draft a permit renewal",
        CODE,
        Arg("--permit", True),
        Arg("--requested-expires-on", True),
    ),
    Command(
        "renewals",
        "permit_renewals",
        "list permit renewals",
        "--permit",
        Arg("--status", specs.RENEWAL_STATUSES),
    ),
    Command(
        "renewal-transition",
        "permit_renewal_transition",
        "move a renewal",
        CODE,
        Arg("status", specs.RENEWAL_STATUSES),
        "--on-date",
        Arg("--note", ""),
    ),
    Command(
        "expiring", "permit_expiring", "permits expiring soon", Arg("--within-days", 180), AS_OF
    ),
    Command(
        "renewal-forecast",
        "permit_renewal_forecast",
        "renewal start-by forecast",
        AS_OF,
        Arg("--lead-days", int),
        Arg("--buffer-days", 30),
        Arg("--horizon-days", 730),
    ),
    Command(
        "renewal-worklist",
        "permit_renewal_worklist",
        "renewals to start soon",
        AS_OF,
        Arg("--lead-days", int),
        Arg("--buffer-days", 30),
        Arg("--within-days", 90),
    ),
    Command(
        "statistics",
        "permit_statistics",
        "percentile/rolling compliance",
        CODE,
        Arg("--parameter", specs.PARAMETERS, True),
        Arg("--percentile", 95.0),
        Arg("--rolling-window", 7),
        SINCE,
        UNTIL,
    ),
)


def register_permit(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, PERMIT)


def register_sample(leaf: Leaf, group: Group) -> None:
    g = group("sample", "samples and lab results")
    cmd = code_leaf(leaf, g, "add", "sample_add", "record a sample")
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--sampled-at", required=True)
    cmd.add_argument("--sampler", required=True)
    cmd.add_argument("--unit")
    cmd = leaf(g, "list", "sample_list", "list samples")
    plant_arg(cmd)
    cmd.add_argument("--point", choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--limit", type=int, default=100)
    cmd = leaf(g, "result-add", "result_add", "add a lab result")
    cmd.add_argument("sample")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--method", default="")
    cmd = leaf(g, "results", "result_list", "list lab results")
    cmd.add_argument("sample")
    cmd = leaf(g, "custody", "sample_custody", "record a custody hand-off")
    cmd.add_argument("sample")
    cmd.add_argument("--from", dest="handed_from", required=True)
    cmd.add_argument("--to", dest="handed_to", required=True)
    cmd.add_argument("--at", required=True)
    cmd.add_argument("--condition", default="sealed", choices=specs.CUSTODY_CONDITIONS)
    cmd.add_argument("--seal-code", default="")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "custody-chain", "sample_custody_chain", "show the custody chain")
    cmd.add_argument("sample")
    cmd = code_leaf(leaf, g, "qa-add", "qa_add", "record a laboratory QA check")
    plant_arg(cmd, required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--kind", required=True, choices=specs.QA_KINDS)
    cmd.add_argument("--checked-on", required=True)
    cmd.add_argument("--expected", type=float, required=True)
    cmd.add_argument("--measured", type=float, required=True)
    cmd.add_argument("--analyst", default="")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "qa-list", "qa_list", "list laboratory QA checks")
    plant_arg(cmd)
    cmd.add_argument("--kind", choices=specs.QA_KINDS)
    cmd.add_argument("--parameter", choices=specs.PARAMETERS)
    cmd.add_argument("--failures-only", action="store_true")
    cmd = leaf(g, "qa-summary", "qa_summary", "QA pass rates by kind and parameter")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def register_schedule(leaf: Leaf, group: Group) -> None:
    g = group("schedule", "sampling schedules")
    cmd = code_leaf(leaf, g, "add", "schedule_add", "add a sampling schedule")
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--frequency-days", type=int, required=True)
    cmd.add_argument("--starts-on", required=True)
    cmd = leaf(g, "list", "schedule_list", "list sampling schedules")
    plant_arg(cmd)
    cmd.add_argument("--active-only", action="store_true")
    cmd = leaf(g, "due", "schedule_due", "schedules due for sampling")
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "complete", "schedule_complete", "complete a schedule with a sample")
    cmd.add_argument("--sample", required=True)
    code_leaf(leaf, g, "deactivate", "schedule_deactivate", "deactivate a schedule")
    code_leaf(leaf, g, "activate", "schedule_activate", "activate a schedule")


def register_compliance_checks(sub: Any, leaf: Leaf) -> None:
    cmd = leaf(sub, "compliance", "compliance_check", "check permit compliance")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(sub, "removal", "removal", "removal efficiency")
    plant_arg(cmd, required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--on-date")
