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


SAMPLE = CommandGroup(
    "sample",
    "samples and lab results",
    Command(
        "add",
        "sample_add",
        "record a sample",
        CODE,
        PLANT_REQUIRED,
        Arg("--point", specs.SAMPLE_POINTS, True),
        Arg("--sampled-at", True),
        Arg("--sampler", True),
        "--unit",
    ),
    Command(
        "list",
        "sample_list",
        "list samples",
        PLANT,
        Arg("--point", specs.SAMPLE_POINTS),
        Arg("--limit", 100),
    ),
    Command(
        "result-add",
        "result_add",
        "add a lab result",
        "sample",
        Arg("parameter", specs.PARAMETERS),
        Arg("value", float),
        "unit",
        Arg("--method", ""),
    ),
    Command("results", "result_list", "list lab results", "sample"),
    Command(
        "custody",
        "sample_custody",
        "record a custody hand-off",
        "sample",
        Arg("--from", str, True, dest="handed_from"),
        Arg("--to", str, True, dest="handed_to"),
        Arg("--at", True),
        Arg("--condition", specs.CUSTODY_CONDITIONS, "sealed"),
        Arg("--seal-code", ""),
        Arg("--note", ""),
    ),
    Command("custody-chain", "sample_custody_chain", "show the custody chain", "sample"),
    Command(
        "qa-add",
        "qa_add",
        "record a laboratory QA check",
        CODE,
        PLANT_REQUIRED,
        Arg("--parameter", specs.PARAMETERS, True),
        Arg("--kind", specs.QA_KINDS, True),
        Arg("--checked-on", True),
        Arg("--expected", float, True),
        Arg("--measured", float, True),
        Arg("--analyst", ""),
        Arg("--note", ""),
    ),
    Command(
        "qa-list",
        "qa_list",
        "list laboratory QA checks",
        PLANT,
        Arg("--kind", specs.QA_KINDS),
        Arg("--parameter", specs.PARAMETERS),
        Arg("--failures-only", bool),
    ),
    Command("qa-summary", "qa_summary", "QA pass rates by kind and parameter", PLANT, SINCE, UNTIL),
)


def register_sample(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, SAMPLE)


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
