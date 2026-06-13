"""Argument definitions for permit-limit forecasting depth."""

from __future__ import annotations

from settlepoint import permit_accuracy, permit_alerts, permit_percentile, permit_terms, specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import Arg, CommandGroup, command, register_group

PLANT = Arg("--plant")
AS_OF = Arg("--as-of")
TERM = Arg("--term", True)
HORIZON = Arg("--horizon-days", 90)
LOOKBACK = Arg("--lookback-days", 365)

PERMIT_LIMIT_GROUP = CommandGroup(
    "permit-limit",
    "consent limit terms and percentile forecasting",
    command(
        "term-add",
        "draft a consent limit term",
        "code",
        Arg("--permit", True),
        Arg("--parameter", specs.PARAMETERS, True),
        Arg("--limit-value", float, True),
        Arg("--unit", True),
        Arg("--effective-from", True),
        Arg("--limit-kind", permit_terms.LIMIT_KINDS, "percentile"),
        Arg("--percentile", float),
        Arg("--averaging", specs.AVERAGING_PERIODS, "daily"),
        Arg("--window-days", 90),
        Arg("--alert-fraction", 0.85),
        Arg("--effective-to"),
        Arg("--note", ""),
    ),
    command(
        "term-list",
        "list consent limit terms",
        Arg("--permit"),
        Arg("--parameter", specs.PARAMETERS),
        Arg("--status", permit_terms.TERM_STATUSES),
        Arg("--limit-kind", permit_terms.LIMIT_KINDS),
    ),
    command("term-show", "show a consent limit term", "code"),
    command(
        "term-status",
        "activate, supersede or retire a term (supervisor)",
        "code",
        Arg("status", permit_terms.TERM_STATUSES),
    ),
    command("register-summary", "limit-term register depth", PLANT, AS_OF),
    command("forecast", "preview a term percentile forecast", TERM, HORIZON, LOOKBACK, AS_OF),
    command(
        "run-add",
        "freeze a percentile forecast run",
        "code",
        TERM,
        HORIZON,
        LOOKBACK,
        AS_OF,
        Arg("--alert-code"),
    ),
    command(
        "run-list",
        "list frozen forecast runs",
        Arg("--term"),
        Arg("--status", permit_percentile.RUN_STATUSES),
    ),
    command("run-show", "show a frozen forecast run", "code"),
    command("run-supersede", "supersede an issued forecast run", "code"),
    command(
        "verify",
        "score a run against actual effluent results",
        "code",
        Arg("--run", True),
        Arg("--verified-on"),
    ),
    command(
        "verification-list",
        "list forecast verifications",
        Arg("--term"),
        Arg("--verdict", permit_accuracy.VERDICTS),
    ),
    command("accuracy", "forecast accuracy summary", PLANT, Arg("--permit")),
    command("headroom", "projected headroom by term, tightest first", PLANT, AS_OF),
    command("risk-register", "breach-risk scoring per consent", PLANT, AS_OF),
    command(
        "alert-list",
        "list threshold alerts",
        Arg("--term"),
        Arg("--status", permit_alerts.ALERT_STATUSES),
        Arg("--level", permit_alerts.ALERT_LEVELS),
    ),
    command(
        "alert-status",
        "acknowledge or resolve an alert",
        "code",
        Arg("status", permit_alerts.ALERT_STATUSES),
        Arg("--on-date"),
        Arg("--note", ""),
    ),
)


def register_permit_limit(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, PERMIT_LIMIT_GROUP)
