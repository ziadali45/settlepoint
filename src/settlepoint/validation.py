"""Input validation and parsing shared by every domain module.

``specs`` declares the allowed values (enumerations, units, limits);
this module checks raw caller input against rules of that kind and
turns it into checked values: codes, text, choices, numbers, dates
and exact money amounts. Nothing here touches the database.
``specs`` re-exports these helpers for existing callers.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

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


def optional_positive(value: float | None, field: str) -> float | None:
    """Validate an optional dimension; unmeasured stays ``None``.

    Registry entities carry optional physical dimensions (depth,
    area, volume) where ``None`` means "not recorded", which must
    stay distinct from a measured zero the positive check refuses.
    """
    return require_positive(value, field) if value is not None else None


def require_positive(value: float, field: str) -> float:
    if value != value or value in (float("inf"), float("-inf")):
        raise invalid(field, "must be a finite number")
    if value <= 0:
        raise invalid(field, "must be greater than zero")
    return value


def require_positive_at_most(value: float, field: str, maximum: float) -> float:
    """A positive quantity with a stated ceiling (accuracy, share)."""
    checked = require_positive(value, field)
    if checked > maximum:
        raise invalid(field, f"must be at most {maximum:g}")
    return checked


def require_positive_int(value: int, field: str) -> int:
    """A whole-number count or interval of at least one.

    Booleans are refused even though ``bool`` subclasses ``int``:
    ``True`` as a service interval is a caller bug, not one day.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise invalid(field, "must be a positive whole number")
    return value


def require_finite(value: float, field: str) -> float:
    """A signed quantity that must be a real number (distance, level)."""
    if value != value or value in (float("inf"), float("-inf")):
        raise invalid(field, "must be a finite number")
    return value


def require_low_below_high(low: float | None, high: float | None) -> float | None:
    """A low alarm threshold, checked against its high partner.

    Either threshold may be unset; when both are set the band must
    have positive width or every reading breaches one side.
    """
    if low is not None and high is not None and low >= high:
        raise invalid("low_threshold", "must be below high_threshold")
    return low


def require_non_negative_int(value: int, field: str) -> int:
    """A whole-number count or cent amount that may be zero."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number")
    if value < 0:
        raise invalid(field, "must not be negative")
    return value


def require_int_between(value: int, field: str, low: int, high: int) -> int:
    """A whole number inside a stated inclusive range."""
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise invalid(field, f"must be a whole number between {low} and {high}")
    return value


def require_condition_grade(value: int, field: str = "condition_grade") -> int:
    """A 1-5 condition grade, whole numbers only (booleans refused)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number from 1 to 5")
    if value < 1 or value > 5:
        raise invalid(field, "must be between 1 and 5")
    return value


def require_non_negative(value: float, field: str) -> float:
    if value != value or value in (float("inf"), float("-inf")):
        raise invalid(field, "must be a finite number")
    if value < 0:
        raise invalid(field, "must not be negative")
    return value


def optional_non_negative(values: dict[str, float | None]) -> dict[str, float | None]:
    """Validate a bundle of optional non-negative measurements.

    Daily-reading recorders accept several optional quantities;
    each is either unmeasured (``None``, kept distinct from a
    measured zero) or a finite non-negative number.
    """
    return {
        name: None if value is None else require_non_negative(value, name)
        for name, value in values.items()
    }


def parse_date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise invalid(field, "must be an ISO date (YYYY-MM-DD)") from None


def parse_datetime(value: str, field: str) -> datetime:
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise invalid(field, "must be an ISO datetime") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def as_of_day(as_of: str | None) -> date:
    """The reference day for due/expiring queries: given, else today (UTC)."""
    return parse_date(as_of, "as_of") if as_of else now_utc().date()


def require_whole(value: int, field: str, low: int, high: int, unit: str = "") -> int:
    """A whole number inside a stated range; bools are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, f"must be a whole number{unit}")
    if not low <= value <= high:
        raise invalid(field, f"must be between {low} and {high}{unit}")
    return value


def require_within_days(within_days: int) -> int:
    if within_days < 0 or within_days > 3650:
        raise invalid("within_days", "must be between 0 and 3650")
    return within_days


def days_before(day: date, days: int) -> str:
    """ISO date ``days`` before ``day``: the start of a lookback window."""
    return (day - timedelta(days=days)).isoformat()


def expiring_params(within_days: int, as_of: str | None) -> tuple[str, str, int]:
    """SQL parameters for ``days_left`` + ``expires_on <= date(?, '+N days')``."""
    day = as_of_day(as_of).isoformat()
    return day, day, require_within_days(within_days)


def require_date_range(since: str, until: str) -> tuple[str, str]:
    """Validate a required since/until pair; return ISO dates."""
    since_day = parse_date(since, "since")
    until_day = parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    return since_day.isoformat(), until_day.isoformat()


def optional_date_range(
    since: str | None, until: str | None
) -> tuple[str | None, str | None, str | None, str | None]:
    """SQL parameters for ``(? IS NULL OR day >= ?) AND (? IS NULL OR day <= ?)``."""
    since_day = parse_date(since, "since") if since else None
    until_day = parse_date(until, "until") if until else None
    if since_day and until_day and until_day < since_day:
        raise invalid("until", "must not precede since")
    since_iso = since_day.isoformat() if since_day else None
    until_iso = until_day.isoformat() if until_day else None
    return since_iso, since_iso, until_iso, until_iso


def optional_datetime_range(
    since: str | None, until: str | None
) -> tuple[str | None, str | None, str | None, str | None]:
    """Datetime counterpart of :func:`optional_date_range`."""
    since_dt = parse_datetime(since, "since") if since else None
    until_dt = parse_datetime(until, "until") if until else None
    if since_dt and until_dt and until_dt < since_dt:
        raise invalid("until", "must not precede since")
    since_iso = format_datetime(since_dt) if since_dt else None
    until_iso = format_datetime(until_dt) if until_dt else None
    return since_iso, since_iso, until_iso, until_iso


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_money_cents(value: str, field: str, *, allow_negative: bool = False) -> int:
    """Parse a USD amount into exact integer cents; fractional cents fail."""
    try:
        amount = Decimal(value.strip())
    except InvalidOperation:
        raise invalid(field, "must be a decimal amount") from None
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise invalid(field, "fractional cents are not accepted")
    if cents < 0 and not allow_negative:
        raise invalid(field, "must not be negative")
    return int(cents)


def parse_tariff_millicents(value: str, field: str) -> int:
    """Parse a USD-per-unit tariff into exact milli-cents per unit.

    Energy tariffs are fractions of a cent (for example $0.125/kWh), so
    cents are too coarse; milli-cents keep the arithmetic exact.
    """
    try:
        amount = Decimal(value.strip())
    except InvalidOperation:
        raise invalid(field, "must be a decimal amount") from None
    millicents = amount * 100_000
    if millicents != millicents.to_integral_value():
        raise invalid(field, "tariff is finer than a milli-cent")
    if millicents < 0:
        raise invalid(field, "must not be negative")
    return int(millicents)


def value_cents(quantity: float, unit_cost_cents: int) -> int:
    """Value a measured quantity at an integer-cent unit cost.

    Quantities are physical measurements (kilograms dosed, litres
    in stock), so the product can land between cents; it is rounded
    half-up to the nearest cent through Decimal on the quantity's
    decimal spelling, never through binary-float multiplication,
    and the result is integer cents like every stored amount.
    """
    exact = Decimal(str(quantity)) * unit_cost_cents
    return int(exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"
