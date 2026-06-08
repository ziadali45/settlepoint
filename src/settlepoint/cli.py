"""Command-line entry point: parse, dispatch, format.

Exit-code contract: 0 answered, 1 negative/partial answer (permit
violations, reorder alerts, overdue work, partial import), 2 unusable
input or environment. JSON mode always emits one JSON document on
stdout; logs and diagnostics go to stderr and never pollute it.

Argument definitions live in ``cli_parser*``, handlers in
``cli_handlers_*``, and text rendering in ``cli_render``. This module
only wires them together, resolving environment configuration once.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from settlepoint import permissions, transfer_backup
from settlepoint.cli_handlers_admin import ADMIN_HANDLERS
from settlepoint.cli_handlers_air import AIR_HANDLERS
from settlepoint.cli_handlers_analytics import ANALYTICS_HANDLERS
from settlepoint.cli_handlers_billing import BILLING_HANDLERS
from settlepoint.cli_handlers_carbon_accounting import CARBON_ACCOUNTING_HANDLERS
from settlepoint.cli_handlers_chemicals import CHEMICAL_HANDLERS
from settlepoint.cli_handlers_compliance import COMPLIANCE_HANDLERS
from settlepoint.cli_handlers_dose import DOSE_HANDLERS
from settlepoint.cli_handlers_energy import ENERGY_HANDLERS
from settlepoint.cli_handlers_energy_plan import ENERGY_PLAN_HANDLERS
from settlepoint.cli_handlers_flow import FLOW_HANDLERS
from settlepoint.cli_handlers_hydro import HYDRO_HANDLERS
from settlepoint.cli_handlers_hydro_cal import HYDRO_CAL_HANDLERS
from settlepoint.cli_handlers_lab import LAB_HANDLERS
from settlepoint.cli_handlers_network import NETWORK_HANDLERS
from settlepoint.cli_handlers_network_ops import NETWORK_OPS_HANDLERS
from settlepoint.cli_handlers_odour_trade import ODOUR_TRADE_HANDLERS
from settlepoint.cli_handlers_ops import OPERATIONS_HANDLERS
from settlepoint.cli_handlers_outfall import OUTFALL_HANDLERS
from settlepoint.cli_handlers_permit_limit import PERMIT_LIMIT_HANDLERS
from settlepoint.cli_handlers_process import PROCESS_HANDLERS
from settlepoint.cli_handlers_pump_chem import PUMP_CHEM_HANDLERS
from settlepoint.cli_handlers_rehab import REHAB_HANDLERS
from settlepoint.cli_handlers_resilience import RESILIENCE_HANDLERS
from settlepoint.cli_handlers_resources import RESOURCE_HANDLERS
from settlepoint.cli_handlers_reuse import REUSE_HANDLERS
from settlepoint.cli_handlers_safety import SAFETY_HANDLERS
from settlepoint.cli_handlers_sediment_dbp import SEDIMENT_DBP_HANDLERS
from settlepoint.cli_handlers_sludge_logistics import SLUDGE_LOGISTICS_HANDLERS
from settlepoint.cli_handlers_sludge_routes import SLUDGE_ROUTE_HANDLERS
from settlepoint.cli_handlers_solids import SOLIDS_HANDLERS
from settlepoint.cli_handlers_storm_compliance import STORM_COMPLIANCE_HANDLERS
from settlepoint.cli_handlers_toxicity import TOXICITY_HANDLERS
from settlepoint.cli_handlers_trade_charging import TRADE_CHARGING_HANDLERS
from settlepoint.cli_handlers_treatment import TREATMENT_HANDLERS
from settlepoint.cli_handlers_waste_streams import WASTE_STREAM_HANDLERS
from settlepoint.cli_parser import build_parser, leaf_commands
from settlepoint.cli_render import render_text
from settlepoint.cli_support import Handler, ok
from settlepoint.error_tracking import capture_exception, init_error_tracking
from settlepoint.errors import DomainError
from settlepoint.logging_setup import ENV_DB, LogConfig, configure_logging
from settlepoint.store import Store

__all__ = ["HANDLERS", "build_parser", "leaf_commands", "main"]

HANDLERS: dict[str, Handler] = {
    **OPERATIONS_HANDLERS,
    **NETWORK_HANDLERS,
    **RESOURCE_HANDLERS,
    **ADMIN_HANDLERS,
    **ANALYTICS_HANDLERS,
    **PROCESS_HANDLERS,
    **TREATMENT_HANDLERS,
    **SOLIDS_HANDLERS,
    **COMPLIANCE_HANDLERS,
    **CHEMICAL_HANDLERS,
    **BILLING_HANDLERS,
    **SAFETY_HANDLERS,
    **ENERGY_HANDLERS,
    **WASTE_STREAM_HANDLERS,
    **DOSE_HANDLERS,
    **HYDRO_HANDLERS,
    **SLUDGE_ROUTE_HANDLERS,
    **ENERGY_PLAN_HANDLERS,
    **FLOW_HANDLERS,
    **AIR_HANDLERS,
    **NETWORK_OPS_HANDLERS,
    **REUSE_HANDLERS,
    **PUMP_CHEM_HANDLERS,
    **ODOUR_TRADE_HANDLERS,
    **RESILIENCE_HANDLERS,
    **LAB_HANDLERS,
    **TRADE_CHARGING_HANDLERS,
    **STORM_COMPLIANCE_HANDLERS,
    **CARBON_ACCOUNTING_HANDLERS,
    **SLUDGE_LOGISTICS_HANDLERS,
    **SEDIMENT_DBP_HANDLERS,
    **TOXICITY_HANDLERS,
    **OUTFALL_HANDLERS,
    **REHAB_HANDLERS,
    **PERMIT_LIMIT_HANDLERS,
    **HYDRO_CAL_HANDLERS,
}
DEFAULT_DB = "settlepoint.db"


def _emit_error(exc: DomainError, as_json: bool) -> None:
    if as_json:
        print(json.dumps(exc.to_dict(), indent=2, sort_keys=True))
    else:
        print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = LogConfig.from_env(os.environ).with_level(args.log_level)
        init_error_tracking(os.environ)
    except DomainError as exc:
        _emit_error(exc, bool(args.json))
        return 2
    logger = configure_logging(config)
    db_path = args.db or os.environ.get(ENV_DB) or DEFAULT_DB
    handler = HANDLERS.get(str(args.handler))
    if handler is None:  # pragma: no cover - parser only sets known handlers
        parser.error(f"unknown command {args.handler}")
    started = time.monotonic()
    logger.info("command started", extra={"handler": str(args.handler)})
    try:
        if args.handler == "restore":
            # Restore replaces the --db file. When a database already
            # exists there, check the actor's role in it first, then
            # close it before replacing the file.
            if Path(db_path).exists():
                with Store(db_path) as store:
                    permissions.authorize(store, "restore", args.actor)
            else:
                permissions.authorize_restore_source(args.path, args.actor)
            payload, code = ok(transfer_backup.restore_database(args.path, db_path))
        else:
            with Store(db_path) as store:
                permissions.authorize(store, str(args.handler), args.actor)
                payload, code = handler(store, args)
    except DomainError as exc:
        logger.warning(
            "command failed",
            extra={"handler": str(args.handler), "exit_code": 2, "error_code": exc.code},
        )
        _emit_error(exc, bool(args.json))
        return 2
    except (sqlite3.Error, OSError) as exc:
        logger.warning(
            "command failed",
            extra={"handler": str(args.handler), "exit_code": 2, "error_code": "environment"},
        )
        if args.json:
            print(
                json.dumps({"error": "environment", "message": str(exc)}, indent=2, sort_keys=True)
            )
        else:
            print(f"error [environment]: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        # Unhandled: report to error tracking when enabled, then let the
        # traceback propagate exactly as it would without tracking.
        capture_exception(exc)
        logger.error(
            "command crashed", extra={"handler": str(args.handler), "error_code": "unhandled"}
        )
        raise
    duration_ms = round((time.monotonic() - started) * 1000, 3)
    logger.info(
        "command finished",
        extra={"handler": str(args.handler), "exit_code": code, "duration_ms": duration_ms},
    )
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    else:
        print(render_text(payload))
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
