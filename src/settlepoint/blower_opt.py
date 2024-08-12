"""Blower registry and dated dissolved-oxygen observations.

Aeration is usually a works' largest electricity load, so each
observation pairs the air actually blown and the power drawn with
the load actually removed that day. Oxygen demand is stated, not
hidden: 1.1 kg O2 per kg BOD5 removed plus 4.57 kg O2 per kg of
nitrogen removed (nitrification stoichiometry), against 0.30 kg
of oxygen in each normal cubic metre of air. The implied oxygen
transfer efficiency and the specific energy per kilogram of
oxygen, BOD and nitrogen therefore follow from measured inputs
alone, and an implausible efficiency flags the observation rather
than being clamped into a credible-looking number.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
BLOWER_STATUSES = ("in_service", "standby", "maintenance", "retired")
_BLOWER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "maintenance", "retired"),
    "standby": ("in_service", "maintenance", "retired"),
    "maintenance": ("in_service", "standby", "retired"),
    "retired": (),
}
O2_KG_PER_NM3_AIR = 0.30
O2_KG_PER_KG_BOD = 1.1
O2_KG_PER_KG_NITROGEN = 4.57
DO_LOW_MG_L = 1.0
DO_HIGH_MG_L = 2.5
MAX_PLAUSIBLE_OTE_PCT = 60.0
LOW_OTE_FRACTION_OF_DESIGN = 0.6
HIGH_SPECIFIC_KWH_PER_KG_O2 = 1.5


def oxygen_demand_kg(bod_removed_kg: float, nitrogen_removed_kg: float) -> float:
    """Actual oxygen requirement for the removed load, in kg O2."""
    return O2_KG_PER_KG_BOD * bod_removed_kg + O2_KG_PER_KG_NITROGEN * nitrogen_removed_kg


def do_saturation_mg_l(temperature_c: float) -> float:
    """Clean-water DO saturation at one atmosphere (APHA polynomial)."""
    temp = temperature_c
    return 14.652 - 0.41022 * temp + 0.007991 * temp**2 - 0.000077774 * temp**3


def create_blower(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    rated_airflow_nm3_h: float,
    rated_power_kw: float,
    *,
    basin: str = "",
    min_turndown_pct: float = 40.0,
    design_ote_pct: float = 25.0,
) -> Row:
    """Register one blower with its rated duty and turndown floor."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    basin = specs.optional_text(basin, "basin")
    airflow = specs.require_positive(rated_airflow_nm3_h, "rated_airflow_nm3_h")
    power = specs.require_positive(rated_power_kw, "rated_power_kw")
    turndown = specs.require_positive_at_most(min_turndown_pct, "min_turndown_pct", 100.0)
    ote = specs.require_positive_at_most(design_ote_pct, "design_ote_pct", 100.0)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("blowers", code):
            raise duplicate("blower", code)
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO blowers (code, plant_code, name, basin, rated_airflow_nm3_h,"
            " rated_power_kw, min_turndown_pct, design_ote_pct, status, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?, ?)",
            (code, plant["code"], name, basin, airflow, power, turndown, ote, now, now),
        )
        store.audit(actor, "create", "blower", code, f"plant={plant['code']}")
    return get_blower(store, code)


def get_blower(store: Store, code: str) -> Row:
    return store.fetch_code("blowers", "blower", code)


def list_blowers(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    filters = specs.code_status_filters("plant_code", plant_code, "plant", status, BLOWER_STATUSES)
    return store.list_rows("blowers", "plant_code, code", filters)


def set_blower_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, BLOWER_STATUSES, "status")
    with store.transaction():
        blower = get_blower(store, code)
        specs.require_transition(
            "blower", _BLOWER_TRANSITIONS, str(blower["status"]), target, allow_same=True
        )
        store.execute(
            "UPDATE blowers SET status = ?, updated_at = ? WHERE code = ?",
            (target, specs.format_datetime(specs.now_utc()), blower["code"]),
        )
        store.audit(actor, "status", "blower", str(blower["code"]), f"{blower['status']}->{target}")
    return get_blower(store, code)
