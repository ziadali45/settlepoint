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
from settlepoint.errors import conflict, duplicate, invalid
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


def observation_verdict(row: Row, blower: Row) -> Row:
    """Derived transfer, specific-energy and cost figures for one day."""
    airflow = float(row["airflow_nm3_h"])
    power = float(row["power_kw"])
    hours = float(row["run_hours"])
    energy_kwh = power * hours
    air_nm3 = airflow * hours
    o2_supplied = air_nm3 * O2_KG_PER_NM3_AIR
    bod_kg = float(row["bod_removed_kg"])
    nitrogen_kg = float(row["nitrogen_removed_kg"])
    demand = oxygen_demand_kg(bod_kg, nitrogen_kg)
    ote_pct = 100.0 * demand / o2_supplied if o2_supplied > 0 else None
    specific_o2 = energy_kwh / demand if demand > 0 else None
    rated_airflow = float(blower["rated_airflow_nm3_h"])
    saturation = do_saturation_mg_l(float(row["temperature_c"]))
    problems: list[str] = []
    if float(row["do_mg_l"]) > DO_HIGH_MG_L:
        problems.append("over_aeration")
    if float(row["do_mg_l"]) < DO_LOW_MG_L and demand > 0:
        problems.append("under_aeration")
    if airflow > rated_airflow:
        problems.append("above_rated_airflow")
    if power > float(blower["rated_power_kw"]):
        problems.append("above_rated_power")
    if 0 < airflow < rated_airflow * float(blower["min_turndown_pct"]) / 100.0:
        problems.append("below_turndown")
    if airflow == 0 and demand > 0:
        problems.append("blower_off_with_load")
    if airflow > 0 and demand == 0:
        problems.append("air_without_load")
    if power > 0 and airflow == 0:
        problems.append("power_without_air")
    if airflow > 0 and power == 0:
        problems.append("air_without_power")
    if ote_pct is not None and ote_pct > MAX_PLAUSIBLE_OTE_PCT:
        problems.append("implausible_transfer_efficiency")
    elif ote_pct is not None and ote_pct < LOW_OTE_FRACTION_OF_DESIGN * float(
        blower["design_ote_pct"]
    ):
        problems.append("low_transfer_efficiency")
    if specific_o2 is not None and specific_o2 > HIGH_SPECIFIC_KWH_PER_KG_O2:
        problems.append("high_specific_energy")
    return {
        "energy_kwh": round(energy_kwh, 3),
        "air_nm3": round(air_nm3, 3),
        "oxygen_supplied_kg": round(o2_supplied, 3),
        "oxygen_demand_kg": round(demand, 3),
        "ote_pct": round(ote_pct, 2) if ote_pct is not None else None,
        "kwh_per_kg_o2": round(specific_o2, 4) if specific_o2 is not None else None,
        "kwh_per_kg_bod": round(energy_kwh / bod_kg, 4) if bod_kg > 0 else None,
        "kwh_per_kg_nitrogen": round(energy_kwh / nitrogen_kg, 4) if nitrogen_kg > 0 else None,
        "kwh_per_nm3_air": round(energy_kwh / air_nm3, 5) if air_nm3 > 0 else None,
        "energy_cost_cents": round(energy_kwh * int(row["tariff_millicents_per_kwh"]) / 1000.0),
        "airflow_load_pct": round(100.0 * airflow / rated_airflow, 2),
        "power_load_pct": round(100.0 * power / float(blower["rated_power_kw"]), 2),
        "do_saturation_mg_l": round(saturation, 3),
        "do_saturation_pct": round(100.0 * float(row["do_mg_l"]) / saturation, 2),
        "problems": problems,
    }


def bounded_measurement(value: float, field: str, maximum: float) -> float:
    """A non-negative measurement with a stated physical ceiling."""
    checked = specs.require_non_negative(value, field)
    if checked > maximum:
        raise invalid(field, f"must be at most {maximum:g}")
    return checked


def record_observation(
    store: Store,
    actor: str | None,
    code: str,
    blower_code: str,
    observed_on: str,
    airflow_nm3_h: float,
    power_kw: float,
    do_mg_l: float,
    bod_removed_kg: float,
    nitrogen_removed_kg: float,
    *,
    run_hours: float = 24.0,
    temperature_c: float = 15.0,
    flow_m3d: float = 0.0,
    tariff_millicents_per_kwh: int = 0,
    note: str = "",
) -> Row:
    """Record one dated DO/airflow/power observation for a blower."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(observed_on, "observed_on").isoformat()
    airflow = specs.require_non_negative(airflow_nm3_h, "airflow_nm3_h")
    power = specs.require_non_negative(power_kw, "power_kw")
    dissolved = bounded_measurement(do_mg_l, "do_mg_l", 20.0)
    bod = specs.require_non_negative(bod_removed_kg, "bod_removed_kg")
    nitrogen = specs.require_non_negative(nitrogen_removed_kg, "nitrogen_removed_kg")
    hours = specs.require_positive_at_most(run_hours, "run_hours", 24.0)
    temperature = bounded_measurement(temperature_c, "temperature_c", 40.0)
    flow = specs.require_non_negative(flow_m3d, "flow_m3d")
    tariff = specs.require_non_negative_int(tariff_millicents_per_kwh, "tariff_millicents_per_kwh")
    note = specs.optional_text(note, "note")
    with store.transaction():
        blower = get_blower(store, blower_code)
        if blower["status"] in ("maintenance", "retired"):
            raise conflict(f"blower {blower['code']} is {blower['status']}; no observation")
        if store.exists("blower_observations", code):
            raise duplicate("blower observation", code)
        same_day = store.query_one(
            "SELECT code FROM blower_observations WHERE blower_code = ? AND observed_on = ?",
            (blower["code"], day),
        )
        if same_day is not None:
            raise conflict(f"blower {blower['code']} already observed on {day}")
        store.execute(
            "INSERT INTO blower_observations (code, blower_code, plant_code, observed_on,"
            " airflow_nm3_h, power_kw, run_hours, do_mg_l, temperature_c, flow_m3d,"
            " bod_removed_kg, nitrogen_removed_kg, tariff_millicents_per_kwh, note,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                blower["code"],
                blower["plant_code"],
                day,
                airflow,
                power,
                hours,
                dissolved,
                temperature,
                flow,
                bod,
                nitrogen,
                tariff,
                note,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "blower_observation", code, str(blower["code"]))
    row = store.fetch_code("blower_observations", "blower observation", code)
    return {**row, **observation_verdict(row, blower)}


def list_observations(
    store: Store,
    plant_code: str | None = None,
    blower_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Observations matching the filters, verdict merged into each."""
    plant = specs.optional_code(plant_code, "plant")
    blower = specs.optional_code(blower_code, "blower")
    rows = store.query_all(
        "SELECT o.*, b.rated_airflow_nm3_h, b.rated_power_kw, b.min_turndown_pct,"
        " b.design_ote_pct FROM blower_observations o"
        " JOIN blowers b ON b.code = o.blower_code"
        " WHERE (? IS NULL OR o.plant_code = ?) AND (? IS NULL OR o.blower_code = ?)"
        " AND (? IS NULL OR o.observed_on >= ?) AND (? IS NULL OR o.observed_on <= ?)"
        " ORDER BY o.observed_on, o.blower_code, o.code",
        (plant, plant, blower, blower, *specs.optional_date_range(since, until)),
    )
    dressed = []
    for row in rows:
        registry = {
            key: row.pop(key)
            for key in (
                "rated_airflow_nm3_h",
                "rated_power_kw",
                "min_turndown_pct",
                "design_ote_pct",
            )
        }
        dressed.append({**row, **observation_verdict(row, registry)})
    return dressed


def plant_observations(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> tuple[Row, list[Row]]:
    """Canonical plant plus its verdict-dressed observations."""
    plant = plants.get_plant(store, plant_code)
    return plant, list_observations(store, str(plant["code"]), None, since, until)
