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
