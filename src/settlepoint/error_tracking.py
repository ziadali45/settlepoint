"""Optional error tracking via Sentry, off unless explicitly enabled.

Tracking is initialised only when ``SETTLEPOINT_SENTRY_DSN`` is set in
the environment the CLI passes in; without it every function here is a
no-op and nothing leaves the machine. When enabled, only unhandled CLI
exceptions are captured explicitly: default integrations and breadcrumbs
are disabled, tracing is off, and data collection is restricted so stack
frame variables, source context, user info and database query data are
never sent. The exception type, message and stack frames (file, function,
line) still go to the configured Sentry project, so only point the DSN
at a project whose access controls you trust.
"""

from __future__ import annotations

from collections.abc import Mapping

import sentry_sdk
from sentry_sdk.transport import Transport
from sentry_sdk.utils import BadDsn

from settlepoint import __version__
from settlepoint.errors import invalid

ENV_SENTRY_DSN = "SETTLEPOINT_SENTRY_DSN"

_enabled = False


def init_error_tracking(env: Mapping[str, str], transport: Transport | None = None) -> bool:
    """Initialise Sentry from ``env``; return whether tracking is on."""
    global _enabled
    dsn = env.get(ENV_SENTRY_DSN, "").strip()
    if not dsn:
        _enabled = False
        return False
    try:
        sentry_sdk.init(
            dsn=dsn,
            release=f"settlepoint@{__version__}",
            transport=transport,
            traces_sample_rate=0.0,
            default_integrations=False,
            max_breadcrumbs=0,
            server_name="",
            data_collection={
                "user_info": False,
                "stack_frame_variables": False,
                "frame_context_lines": 0,
                "database_query_data": False,
                "http_bodies": [],
            },
        )
    except BadDsn:
        _enabled = False
        raise invalid(ENV_SENTRY_DSN, "not a valid Sentry DSN") from None
    _enabled = True
    return True


def capture_exception(exc: BaseException) -> bool:
    """Report ``exc`` if tracking is on; return whether it was sent."""
    if not _enabled:
        return False
    sentry_sdk.capture_exception(exc)
    # The CLI is short-lived: flush so the event leaves before exit.
    sentry_sdk.flush(timeout=2.0)
    return True


def shutdown_error_tracking() -> None:
    """Flush and disable tracking; safe to call when already off."""
    global _enabled
    if _enabled:
        sentry_sdk.flush(timeout=2.0)
        sentry_sdk.get_client().close()
    _enabled = False
