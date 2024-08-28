"""Declarations and input validation shared by every domain module.

This is the bottom layer: enumerations, limits, and parsers that turn raw
caller input into checked values. Nothing here touches the database, so the
same rules apply identically to the CLI, imports, and tests.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from settlepoint.errors import invalid, invalid_transition

PLANT_STATUSES = ("active", "offline", "decommissioned")
UNIT_KINDS = (
    "screening",
    "grit_removal",
    "primary_clarifier",
    "aeration_basin",
    "secondary_clarifier",
    "membrane",
    "disinfection",
    "sludge_thickener",
    "digester",
    "dewatering",
    "pump_station",
    "other",
)
UNIT_STATUSES = ("in_service", "out_of_service", "maintenance")
ASSET_KINDS = (
    "pump",
    "blower",
    "mixer",
    "screen",
    "valve",
    "sensor",
    "motor",
    "uv_lamp",
    "generator",
    "other",
)
ASSET_STATUSES = ("operational", "degraded", "failed", "retired")
CRITICALITIES = ("low", "medium", "high", "critical")
PERMIT_STATUSES = ("active", "suspended", "expired", "revoked")
SAMPLE_POINTS = ("influent", "effluent", "process", "sludge", "receiving_water")
PARAMETERS = (
    "bod5",
    "cod",
    "tss",
    "ammonia_n",
    "total_nitrogen",
    "total_phosphorus",
    "e_coli",
    "ph",
    "dissolved_oxygen",
    "turbidity",
    "oil_grease",
    "chlorine_residual",
)
# Units each parameter may be reported in; anything else is a data-entry error
# we refuse rather than silently convert.
PARAMETER_UNITS: dict[str, tuple[str, ...]] = {
    "bod5": ("mg/L",),
    "cod": ("mg/L",),
    "tss": ("mg/L",),
    "ammonia_n": ("mg/L",),
    "total_nitrogen": ("mg/L",),
    "total_phosphorus": ("mg/L",),
    "e_coli": ("cfu/100mL",),
    "ph": ("pH",),
    "dissolved_oxygen": ("mg/L",),
    "turbidity": ("NTU",),
    "oil_grease": ("mg/L",),
    "chlorine_residual": ("mg/L",),
}
AVERAGING_PERIODS = ("instant", "daily", "weekly", "monthly")
WORK_ORDER_PRIORITIES = ("low", "normal", "high", "urgent")
WORK_ORDER_STATUSES = ("open", "in_progress", "on_hold", "completed", "cancelled")
INCIDENT_SEVERITIES = ("minor", "major", "critical")
INCIDENT_STATUSES = ("open", "contained", "closed")
LICENCE_LEVELS = ("trainee", "operator", "senior", "supervisor")
SHIFT_ROLES = ("operator", "senior_operator", "lab", "maintenance", "on_call")
INVOICE_STATUSES = ("draft", "issued", "part_paid", "paid", "void")
PAYMENT_METHODS = ("bank_transfer", "card", "cheque", "cash", "direct_debit", "other")
ALARM_SEVERITIES = ("low", "medium", "high", "critical")
ALARM_STATUSES = ("active", "acknowledged", "shelved", "cleared")
SHIFT_NAMES = ("day", "swing", "night")
HANDOVER_STATUSES = ("open", "acknowledged")
PURCHASE_ORDER_STATUSES = ("draft", "ordered", "part_received", "received", "cancelled")
ACTION_STATUSES = ("open", "in_progress", "done", "cancelled")
SENSOR_STATUSES = ("active", "maintenance", "retired")
READING_QUALITIES = ("good", "suspect", "bad")
TANKER_STATUSES = ("available", "maintenance", "retired")
TANKER_JOB_KINDS = ("sludge_out", "chemical_in", "liquor_transfer", "washwater")
TANKER_JOB_STATUSES = ("planned", "confirmed", "in_progress", "completed", "cancelled")
ODOUR_SOURCES = (
    "inlet_works",
    "primary_clarifier",
    "aeration_basin",
    "sludge_handling",
    "digester",
    "dewatering",
    "chemical_delivery",
    "network",
    "unknown",
)
ODOUR_STATUSES = ("open", "investigating", "resolved", "closed")
WIND_DIRECTIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "calm")
FIELD_STATUSES = ("available", "resting", "closed")
QA_KINDS = ("duplicate", "spike", "blank", "standard")
ENTRY_PERMIT_STATUSES = ("issued", "closed", "cancelled")
SCREENINGS_KINDS = ("screenings", "grit", "scum", "fats_oils_grease")
SEPTAGE_SOURCES = ("domestic", "commercial", "portable_toilet", "grease_trap")
FIRE_TEST_RESULTS = ("pass", "fail")
CALL_POINT_STATUSES = ("active", "isolated", "removed")
NOISE_PERIODS = ("day", "evening", "night")
LIFTING_KINDS = ("crane", "hoist", "sling", "shackle", "forklift", "access_platform")
LIFTING_STATUSES = ("in_service", "quarantined", "retired")
EXAMINATION_RESULTS = ("pass", "pass_with_defects", "fail")
OUTLET_KINDS = ("tap", "shower", "eyewash", "hose_reel", "dead_leg")
OUTLET_STATUSES = ("active", "removed")
FLOOD_DEFENCE_KINDS = (
    "bund_wall",
    "embankment",
    "flood_gate",
    "demountable_barrier",
    "raised_plinth",
)
BUDGET_CATEGORIES = ("chemicals", "energy", "maintenance", "labour", "sludge_disposal", "other")
MOVEMENT_REASONS = ("delivery", "dosing", "adjustment", "wastage", "return")
CATCHMENT_STATUSES = ("active", "offline", "decommissioned")
MANHOLE_STATUSES = ("operational", "blocked", "damaged", "sealed")
PIPE_MATERIALS = ("clay", "concrete", "pvc", "hdpe", "cast_iron", "steel", "brick", "other")
PIPE_STATUSES = ("in_service", "out_of_service", "collapsed", "abandoned")
INSPECTION_METHODS = ("cctv", "sonar", "visual", "smoke_test", "dye_test")
CALIBRATION_METHODS = ("flow_survey", "level_logger", "tracer", "pump_test", "model_audit")
OVERFLOW_CAUSES = (
    "heavy_rainfall",
    "blockage",
    "pump_failure",
    "power_failure",
    "structural_failure",
    "capacity_exceeded",
    "other",
)
OVERFLOW_STATUSES = ("open", "contained", "closed")
SLUDGE_STATUSES = ("stored", "digesting", "digested", "dewatered", "disposed", "rejected")
DISPOSAL_ROUTES = (
    "land_application",
    "composting",
    "incineration",
    "landfill",
    "external_digestion",
    "other",
)
CONSENT_STATUSES = ("active", "suspended", "expired", "revoked")
CUSTODY_CONDITIONS = ("sealed", "intact", "damaged", "leaking", "temperature_breach")
RENEWAL_STATUSES = ("draft", "submitted", "approved", "rejected", "withdrawn")
MANIFEST_STATUSES = ("prepared", "in_transit", "delivered", "rejected", "cancelled")
SLUDGE_OUTLET_STATUSES = ("active", "suspended", "closed")
SLUDGE_PLAN_STATUSES = ("draft", "confirmed", "completed", "cancelled")
WET_WEATHER_FORECAST_STATUSES = ("issued", "superseded", "verified")
WET_WEATHER_RECOMMENDATIONS = ("none", "monitor", "drawdown", "urgent_drawdown")
FLUSH_ROUTE_STATUSES = ("active", "suspended", "retired")
SEDIMENT_METHODS = ("cctv", "sonar", "manual", "jetting_return")
FUEL_KINDS = ("diesel", "hvo", "kerosene", "lpg")
FUEL_TANK_STATUSES = ("in_service", "maintenance", "out_of_service", "retired")
FUEL_CONSUMPTION_REASONS = ("test", "outage", "exercise", "transfer", "other")
ACTOR_ROLES = ("viewer", "operator", "supervisor", "admin")
CERTIFICATION_KINDS = (
    "plant_operation",
    "confined_space",
    "chemical_handling",
    "electrical",
    "lifting",
    "first_aid",
    "other",
)
STORM_STATUSES = ("forecast", "active", "ended", "reviewed")
STORM_TANK_STATUSES = ("in_service", "out_of_service", "maintenance")
STORM_TANK_EVENT_KINDS = ("fill", "empty", "spill", "inspect", "clean")
FLOW_METER_KINDS = ("electromagnetic", "ultrasonic", "flume", "weir", "area_velocity", "other")
FLOW_METER_STATUSES = ("in_service", "suspect", "out_of_service", "retired")
CALIBRATION_RESULTS = ("pass", "adjusted", "fail")
LAB_JOB_STATUSES = ("received", "in_analysis", "reported", "cancelled")
LAB_SLA_PRIORITIES = ("routine", "urgent", "critical")
TRAINING_COURSE_KINDS = ("induction", "process", "safety", "laboratory", "maintenance", "other")
ENROLMENT_STATUSES = ("booked", "attended", "passed", "failed", "cancelled")
MEMBRANE_TRAIN_STATUSES = ("in_service", "standby", "cleaning", "out_of_service")
GREASE_TRAP_STATUSES = ("in_service", "blocked", "removed")
FOG_INSPECTION_RESULTS = ("compliant", "advisory", "enforcement")
LINING_METHODS = ("cipp", "spiral_wound", "pipe_bursting", "sliplining", "patch", "other")
LINING_PROJECT_STATUSES = ("planned", "in_progress", "complete", "on_hold", "cancelled")
LINING_RUN_STATUSES = ("planned", "installed", "cured", "tested", "accepted", "rejected")
CHARGE_STATUSES = ("draft", "invoiced", "void")
ENERGY_KINDS = ("electricity", "natural_gas", "diesel", "biogas", "solar")
# The unit each energy kind is metered in; anything else is refused
# rather than silently converted.
ENERGY_KIND_UNITS: dict[str, str] = {
    "electricity": "kWh",
    "natural_gas": "m3",
    "diesel": "L",
    "biogas": "m3",
    "solar": "kWh",
}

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


def optional_positive(value: float | None, field: str) -> float | None:
    """Validate an optional dimension; unmeasured stays ``None``.

    Registry entities carry optional physical dimensions (depth,
    area, volume) where ``None`` means "not recorded", which must
    stay distinct from a measured zero the positive check refuses.
    """
    return require_positive(value, field) if value is not None else None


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


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def check_parameter_unit(parameter: str, unit: str) -> tuple[str, str]:
    param = require_choice(parameter, PARAMETERS, "parameter")
    allowed = PARAMETER_UNITS[param]
    if unit not in allowed:
        raise invalid("unit", f"{param} must be reported in {' or '.join(allowed)}")
    return param, unit
