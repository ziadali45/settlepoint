"""Shared types for CLI handlers.

A handler receives the open store and the parsed arguments and returns
``(payload, exit_code)``. Exit code 0 means answered, 1 a negative or
partial answer; unusable input raises a typed domain error instead and
the entry point maps it to exit code 2.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from settlepoint.store import Store

Result = tuple[Any, int]
Handler = Callable[[Store, argparse.Namespace], Result]


def ok(payload: Any) -> Result:
    return payload, 0


def negative_if(payload: Any, condition: bool) -> Result:
    return payload, 1 if condition else 0


def call(fn: Callable[..., Any], *names: str, **kw_names: str) -> Handler:
    """Handler that forwards named CLI arguments to a domain function.

    Positional ``names`` and keyword ``kw_names`` (domain parameter =
    argument name) are read off the parsed namespace; the store is
    always first. This replaces the unpack-call-wrap body every
    thin handler otherwise repeats verbatim.
    """

    def handler(store: Store, args: argparse.Namespace) -> Result:
        return ok(
            fn(
                store,
                *(getattr(args, name) for name in names),
                **{param: getattr(args, name) for param, name in kw_names.items()},
            )
        )

    return handler


def call_negative(
    fn: Callable[..., Any], negative: str | Callable[[Any], bool], *names: str, **kw_names: str
) -> Handler:
    """Like ``call``, but a negative answer exits 1.

    ``negative`` is either a payload key whose truthiness decides
    (``"partial"`` is the common case) or a predicate on the payload.
    """

    def handler(store: Store, args: argparse.Namespace) -> Result:
        result = fn(
            store,
            *(getattr(args, name) for name in names),
            **{param: getattr(args, name) for param, name in kw_names.items()},
        )
        condition = bool(result[negative]) if isinstance(negative, str) else negative(result)
        return negative_if(result, condition)

    return handler


def report_handlers(
    prefix: str,
    summary_fn: Callable[..., Any],
    trend_fn: Callable[..., Any],
    compare_fn: Callable[..., Any],
    summary_negative: Callable[[Any], bool],
) -> dict[str, Handler]:
    """Summary/trend/compare handler triple for one report area."""
    return {
        f"{prefix}_summary": call_negative(summary_fn, summary_negative, "plant", "since", "until"),
        f"{prefix}_trend": call_negative(trend_fn, "partial", "plant"),
        f"{prefix}_compare": call_negative(compare_fn, "partial", "since", "until"),
    }
