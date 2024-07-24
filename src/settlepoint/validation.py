"""Input validation and parsing shared by every domain module.

``specs`` declares the allowed values (enumerations, units, limits);
this module checks raw caller input against rules of that kind and
turns it into checked values: codes, text, choices, numbers, dates
and exact money amounts. Nothing here touches the database, so the
same rules apply identically to the CLI, imports, and tests.
``specs`` re-exports these helpers, so ``specs.require_code`` and
friends keep working for existing callers.
"""

from __future__ import annotations

import re

from settlepoint.errors import invalid, invalid_transition

_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{0,63}$")


def require_code(value: str, field: str = "code") -> str:
    code = value.strip().upper()
    if not _CODE_RE.match(code):
        raise invalid(field, "must be 1-64 chars of A-Z, 0-9, '-' or '_'")
    return code


def require_text(value: str, field: str, *, max_length: int = 500) -> str:
    text = value.strip()
    if not text:
        raise invalid(field, "must not be blank")
    if len(text) > max_length:
        raise invalid(field, f"must be at most {max_length} characters")
    return text


def optional_text(value: str, field: str, *, max_length: int = 500) -> str:
    """Optional free text: stripped, blank allowed, length capped."""
    text = value.strip()
    if len(text) > max_length:
        raise invalid(field, f"must be at most {max_length} characters")
    return text


def require_choice(value: str, choices: tuple[str, ...], field: str) -> str:
    normalised = value.strip().lower()
    if normalised not in choices:
        raise invalid(field, f"must be one of {', '.join(choices)}")
    return normalised


def optional_choice(value: str | None, choices: tuple[str, ...], field: str) -> str | None:
    """Validate an optional filter value; ``None`` stays ``None``."""
    return require_choice(value, choices, field) if value is not None else None


def optional_code(value: str | None, field: str) -> str | None:
    """Validate an optional code filter; blank means no filter."""
    return require_code(value, field) if value else None


def code_status_filters(
    column: str, code_value: str | None, field: str, status: str | None, statuses: tuple[str, ...]
) -> dict[str, str | None]:
    """The code-plus-status optional-filter pair most list queries share.

    Keys are column names for ``Store.list_rows``; ``None`` values mean
    "no constraint" there, so callers pass raw CLI/domain input through
    validation exactly once, here.
    """
    return {
        column: optional_code(code_value, field),
        "status": optional_choice(status, statuses, "status"),
    }


def require_transition(
    entity: str,
    transitions: dict[str, tuple[str, ...]],
    current: str,
    target: str,
    *,
    allow_same: bool = False,
) -> None:
    """Refuse a lifecycle move the entity's transition table forbids.

    ``allow_same`` covers status setters where re-asserting the current
    status is a harmless no-op rather than a transition.
    """
    if allow_same and target == current:
        return
    if target not in transitions.get(current, ()):
        raise invalid_transition(entity, current, target)
