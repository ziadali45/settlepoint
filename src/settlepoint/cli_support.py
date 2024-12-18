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

from settlepoint import specs
from settlepoint.store import Store

Result = tuple[Any, int]
Handler = Callable[[Store, argparse.Namespace], Result]
# One forwarded argument: a namespace name, or a name plus a
# converter for values the CLI spells differently from the domain
# (money text to cents, a --failed flag to a passed boolean).
ArgSpec = str | tuple[str, Callable[[Any], Any]]


def ok(payload: Any) -> Result:
    return payload, 0


def negative_if(payload: Any, condition: bool) -> Result:
    return payload, 1 if condition else 0


def money(field: str) -> Callable[[Any], int]:
    """Converter: decimal money text to exact cents, named field."""
    return lambda value: specs.parse_money_cents(value, field)


def optional_money(field: str) -> Callable[[Any], int | None]:
    """Converter: optional money text; ``None`` stays ``None``."""
    return lambda value: specs.parse_money_cents(value, field) if value is not None else None


def negated(value: Any) -> bool:
    """Converter for ``--failed``-style flags read as their opposite."""
    return not value


def parsed_lines(parser: Callable[[str], Any]) -> Callable[[Any], list[Any]]:
    """Converter: repeatable ``--line`` text to parsed line rows."""
    return lambda raws: [parser(raw) for raw in raws]


def _value(args: argparse.Namespace, spec: ArgSpec) -> Any:
    if isinstance(spec, tuple):
        return spec[1](getattr(args, spec[0]))
    return getattr(args, spec)


def call(fn: Callable[..., Any], *names: ArgSpec, **kw_names: ArgSpec) -> Handler:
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
                *(_value(args, name) for name in names),
                **{param: _value(args, name) for param, name in kw_names.items()},
            )
        )

    return handler


def call_negative(
    fn: Callable[..., Any],
    negative: str | Callable[[Any], bool],
    *names: ArgSpec,
    **kw_names: ArgSpec,
) -> Handler:
    """Like ``call``, but a negative answer exits 1.

    ``negative`` is either a payload key whose truthiness decides
    (``"partial"`` is the common case) or a predicate on the payload.
    """

    def handler(store: Store, args: argparse.Namespace) -> Result:
        result = fn(
            store,
            *(_value(args, name) for name in names),
            **{param: _value(args, name) for param, name in kw_names.items()},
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
