"""CLI handlers for process-control commands.

Thin like every handler module: unpack, call one domain
function, decide the exit code. A process day outside its
stated limits is a negative answer (exit 1), not an error.
"""

from __future__ import annotations

from settlepoint.cli_support import Handler

PROCESS_HANDLERS: dict[str, Handler] = {}
