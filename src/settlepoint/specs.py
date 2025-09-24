"""Declarations shared by every domain module.

This is the bottom layer: the enumerations, unit maps and limits that
say what values are allowed. Checking and parsing raw input against
rules of that kind lives in ``validation``; its helpers are re-exported
here so ``specs.require_code`` and friends keep working for existing
callers. Nothing here touches the database, so the same declarations
apply identically to the CLI, imports, and tests.
"""

from __future__ import annotations

from settlepoint.errors import invalid
from settlepoint.validation import as_of_day as as_of_day
from settlepoint.validation import code_status_filters as code_status_filters
from settlepoint.validation import days_before as days_before
from settlepoint.validation import expiring_params as expiring_params
from settlepoint.validation import format_datetime as format_datetime
from settlepoint.validation import format_money as format_money
from settlepoint.validation import now_utc as now_utc
from settlepoint.validation import optional_choice as optional_choice
from settlepoint.validation import optional_code as optional_code
from settlepoint.validation import optional_date_range as optional_date_range
from settlepoint.validation import optional_datetime_range as optional_datetime_range
from settlepoint.validation import optional_non_negative as optional_non_negative
from settlepoint.validation import optional_positive as optional_positive
from settlepoint.validation import optional_text as optional_text
from settlepoint.validation import parse_date as parse_date
from settlepoint.validation import parse_datetime as parse_datetime
from settlepoint.validation import parse_money_cents as parse_money_cents
from settlepoint.validation import parse_tariff_millicents as parse_tariff_millicents
from settlepoint.validation import require_choice as require_choice
from settlepoint.validation import require_code as require_code
from settlepoint.validation import require_condition_grade as require_condition_grade
from settlepoint.validation import require_date_range as require_date_range
from settlepoint.validation import require_finite as require_finite
from settlepoint.validation import require_int_between as require_int_between
from settlepoint.validation import require_low_below_high as require_low_below_high
from settlepoint.validation import require_non_negative as require_non_negative
from settlepoint.validation import require_non_negative_int as require_non_negative_int
from settlepoint.validation import require_positive as require_positive
from settlepoint.validation import require_positive_at_most as require_positive_at_most
from settlepoint.validation import require_positive_int as require_positive_int
from settlepoint.validation import require_text as require_text
from settlepoint.validation import require_transition as require_transition
from settlepoint.validation import require_whole as require_whole
from settlepoint.validation import require_within_days as require_within_days
from settlepoint.validation import value_cents as value_cents

PLANT_STATUSES = ("active", "offline", "decommissioned")
# Planned-work campaigns (strength sampling, sediment surveys) share
# one lifecycle: planned, then active, then complete or cancelled.
CAMPAIGN_STATUSES = ("planned", "active", "complete", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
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
DROUGHT_STAGES = ("normal", "watch", "restriction", "severe")
DROUGHT_PLAN_STATUSES = ("active", "suspended")
CSO_PROFILE_STATUSES = ("active", "suspended")
CSO_FORECAST_STATUSES = ("issued", "superseded", "verified")
CSO_SEVERITY_BANDS = ("low", "moderate", "high", "severe")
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


def check_parameter_unit(parameter: str, unit: str) -> tuple[str, str]:
    """Check a parameter against the units declared for it above."""
    param = require_choice(parameter, PARAMETERS, "parameter")
    allowed = PARAMETER_UNITS[param]
    if unit not in allowed:
        raise invalid("unit", f"{param} must be reported in {' or '.join(allowed)}")
    return param, unit
