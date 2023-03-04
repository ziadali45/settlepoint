"""Command-line entry point: parse, dispatch, format.

Exit-code contract: 0 answered, 1 negative/partial answer (permit
violations, reorder alerts, overdue work, partial import), 2 unusable
input or environment. JSON mode always emits one JSON document on
stdout; diagnostics never pollute it.

Argument definitions live in ``cli_parser*``, handlers in
``cli_handlers_*``, and text rendering in ``cli_render``. This module
only wires them together.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections.abc import Sequence

from settlepoint import transfer
from settlepoint.cli_handlers_admin import ADMIN_HANDLERS
from settlepoint.cli_handlers_ops import OPERATIONS_HANDLERS
from settlepoint.cli_parser import build_parser, leaf_commands
from settlepoint.cli_render import render_text
from settlepoint.cli_support import Handler, ok
from settlepoint.errors import DomainError
from settlepoint.store import Store

__all__ = ["HANDLERS", "build_parser", "leaf_commands", "main"]

HANDLERS: dict[str, Handler] = {**OPERATIONS_HANDLERS, **ADMIN_HANDLERS}


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS.get(str(args.handler))
    if handler is None:  # pragma: no cover - parser only sets known handlers
        parser.error(f"unknown command {args.handler}")
    try:
        if args.handler == "restore":
            # Close nothing: restore replaces the --db file, so do not open it.
            payload, code = ok(transfer.restore_database(args.path, args.db))
        else:
            with Store(args.db) as store:
                payload, code = handler(store, args)
    except DomainError as exc:
        if args.json:
            print(json.dumps(exc.to_dict(), indent=2, sort_keys=True))
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError) as exc:
        if args.json:
            print(
                json.dumps({"error": "environment", "message": str(exc)}, indent=2, sort_keys=True)
            )
        else:
            print(f"error [environment]: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    else:
        print(render_text(payload))
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
