"""Top-level argument parser assembly.

Global options come before the command. Command groups register
themselves through the ``leaf``/``group`` factories defined here, so a
new command area is one registration function plus its handlers.
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint.cli_parser_admin import register_admin
from settlepoint.cli_parser_air import register_air
from settlepoint.cli_parser_alerts import register_alarm, register_odour
from settlepoint.cli_parser_analytics import register_analytics
from settlepoint.cli_parser_carbon_accounting import register_carbon_accounting
from settlepoint.cli_parser_chemicals import register_chemical, register_stock
from settlepoint.cli_parser_compliance import (
    register_compliance_checks,
    register_permit,
    register_sample,
    register_schedule,
)
from settlepoint.cli_parser_dose import register_dose
from settlepoint.cli_parser_energy_plan import register_energy_plan
from settlepoint.cli_parser_flow import register_flow
from settlepoint.cli_parser_hydro import register_hydro
from settlepoint.cli_parser_hydro_cal import register_hydro_cal
from settlepoint.cli_parser_lab import register_lab_capacity, register_lab_method
from settlepoint.cli_parser_network import register_network
from settlepoint.cli_parser_network_ops import register_network_ops
from settlepoint.cli_parser_odour_trade import register_dispersion, register_trade_risk
from settlepoint.cli_parser_ops import register_operations
from settlepoint.cli_parser_outfall import register_outfall
from settlepoint.cli_parser_permit_limit import register_permit_limit
from settlepoint.cli_parser_process import register_process
from settlepoint.cli_parser_pump_chem import register_chem_supply, register_pump_opt
from settlepoint.cli_parser_rehab import register_rehab
from settlepoint.cli_parser_resilience import register_cctv, register_resilience
from settlepoint.cli_parser_resources import register_resources
from settlepoint.cli_parser_reuse import register_reuse, register_valorisation
from settlepoint.cli_parser_sediment_dbp import register_dbp, register_sediment
from settlepoint.cli_parser_sludge_logistics import register_sludge_logistics
from settlepoint.cli_parser_sludge_routes import register_sludge_routes, register_wet_weather
from settlepoint.cli_parser_storm_compliance import register_storm_compliance
from settlepoint.cli_parser_toxicity import register_toxicity
from settlepoint.cli_parser_trade_charging import register_trade_charging
from settlepoint.logging_setup import LOG_LEVELS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="settlepoint", description="Wastewater treatment plant and sewer network operations"
    )
    parser.add_argument(
        "--db", default=None, help="database path (default: $SETTLEPOINT_DB or settlepoint.db)"
    )
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--actor", default=None, help="who is making a change")
    parser.add_argument(
        "--log-level",
        default=None,
        type=str.upper,
        choices=LOG_LEVELS,
        help="log level (default: $SETTLEPOINT_LOG_LEVEL or WARNING)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def leaf(
        parent: argparse._SubParsersAction[Any], name: str, handler: str, help_text: str
    ) -> argparse.ArgumentParser:
        cmd: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
        cmd.set_defaults(handler=handler)
        return cmd

    def group(name: str, help_text: str) -> argparse._SubParsersAction[Any]:
        cmd = sub.add_parser(name, help=help_text)
        return cmd.add_subparsers(dest=f"{name}_command", required=True)

    register_operations(sub, leaf, group)
    register_permit(leaf, group)
    register_sample(leaf, group)
    register_schedule(leaf, group)
    register_compliance_checks(sub, leaf)
    register_chemical(leaf, group)
    register_stock(leaf, group)
    register_alarm(leaf, group)
    register_odour(leaf, group)
    register_network(sub, leaf, group)
    register_resources(sub, leaf, group)
    register_admin(sub, leaf, group)
    register_analytics(sub, leaf, group)
    register_process(sub, leaf, group)
    register_dose(sub, leaf, group)
    register_hydro(sub, leaf, group)
    register_sludge_routes(sub, leaf, group)
    register_wet_weather(sub, leaf, group)
    register_energy_plan(sub, leaf, group)
    register_flow(sub, leaf, group)
    register_air(sub, leaf, group)
    register_network_ops(sub, leaf, group)
    register_valorisation(sub, leaf, group)
    register_reuse(sub, leaf, group)
    register_pump_opt(sub, leaf, group)
    register_chem_supply(sub, leaf, group)
    register_dispersion(sub, leaf, group)
    register_trade_risk(sub, leaf, group)
    register_resilience(sub, leaf, group)
    register_cctv(sub, leaf, group)
    register_lab_capacity(sub, leaf, group)
    register_lab_method(sub, leaf, group)
    register_trade_charging(sub, leaf, group)
    register_storm_compliance(sub, leaf, group)
    register_carbon_accounting(sub, leaf, group)
    register_sludge_logistics(sub, leaf, group)
    register_sediment(sub, leaf, group)
    register_dbp(sub, leaf, group)
    register_toxicity(sub, leaf, group)
    register_outfall(sub, leaf, group)
    register_rehab(sub, leaf, group)
    register_permit_limit(leaf, group)
    register_hydro_cal(sub, leaf, group)
    return parser


def leaf_commands(parser: argparse.ArgumentParser) -> list[str]:
    """All leaf command paths, e.g. 'plant add' — used by docs tests."""
    found: list[str] = []

    def walk(current: argparse.ArgumentParser, prefix: str) -> None:
        for action in current._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub_parser in action.choices.items():
                    path = f"{prefix} {name}".strip()
                    if sub_parser.get_default("handler"):
                        found.append(path)
                    walk(sub_parser, path)

    walk(parser, "")
    return sorted(found)
