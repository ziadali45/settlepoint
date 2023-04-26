"""Typed errors with stable machine-readable codes.

Every failure a caller can act on is a :class:`DomainError` carrying a stable
``code``. The CLI maps codes to exit status 2 (unusable input/environment);
negative-but-answered results use exit status 1 and are not errors.
"""

from __future__ import annotations


class DomainError(Exception):
    """An expected, caller-actionable failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"error": self.code, "message": self.message}


def invalid(field: str, detail: str) -> DomainError:
    return DomainError("invalid_input", f"{field}: {detail}")


def not_found(entity: str, code: str) -> DomainError:
    return DomainError("not_found", f"{entity} {code!r} does not exist")


def conflict(detail: str) -> DomainError:
    return DomainError("conflict", detail)


def duplicate(entity: str, code: str) -> DomainError:
    return DomainError("duplicate", f"{entity} {code!r} already exists")


def invalid_transition(entity: str, current: str, target: str) -> DomainError:
    return DomainError("invalid_transition", f"{entity} cannot move from {current!r} to {target!r}")


def insufficient(detail: str) -> DomainError:
    return DomainError("insufficient_stock", detail)


def actor_required() -> DomainError:
    return DomainError("actor_required", "mutations require a non-blank --actor")


def internal(detail: str) -> DomainError:
    """An invariant the code relies on did not hold; never caller input."""
    return DomainError("internal_error", detail)
