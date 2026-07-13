"""Nutrient dosing estimates and cold-weather nitrification outlook.

Planning figures derived from the recorded nutrient days in
``nutrients``: carbon and ferric needed to hit stated effluent
targets, and how the plant's own effluent ammonia behaved on
days near a forecast temperature. Constants are named in the
output rather than buried, and an unobserved temperature is
reported partial instead of modelled.
"""

from __future__ import annotations

from typing import Any

from settlepoint import nutrients, plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

# Ferric iron to phosphorus molar ratio for chemical P removal.
FE_TO_P_MOLAR = 1.5
FE_ATOMIC_MASS = 55.85
P_ATOMIC_MASS = 30.97
# COD needed per mg nitrate-N denitrified, practical with yield.
COD_PER_N_DENITRIFIED = 4.5


def dosing_plan(
    flow_m3d: float,
    influent_tn_mg_l: float,
    target_tn_mg_l: float,
    influent_cod_mg_l: float,
    influent_tp_mg_l: float,
    target_tp_mg_l: float,
    *,
    alkalinity_mg_l: float | None = None,
    ammonia_mg_l: float | None = None,
) -> dict[str, Any]:
    """Carbon, ferric and alkalinity needed to hit stated targets.

    Carbon covers the COD shortfall for denitrifying the nitrogen
    that must be removed; ferric uses the stated Fe:P molar
    ratio on the phosphorus to be precipitated. Both are planning
    estimates with constants named, not dose guarantees.
    """
    flow = specs.require_positive(flow_m3d, "flow_m3d")
    tn_in = specs.require_non_negative(influent_tn_mg_l, "influent_tn_mg_l")
    tn_target = specs.require_non_negative(target_tn_mg_l, "target_tn_mg_l")
    cod = specs.require_non_negative(influent_cod_mg_l, "influent_cod_mg_l")
    tp_in = specs.require_non_negative(influent_tp_mg_l, "influent_tp_mg_l")
    tp_target = specs.require_non_negative(target_tp_mg_l, "target_tp_mg_l")
    if tn_target > tn_in:
        raise invalid("target_tn_mg_l", "target exceeds influent; nothing to remove")
    if tp_target > tp_in:
        raise invalid("target_tp_mg_l", "target exceeds influent; nothing to remove")
    nitrogen_to_denitrify = tn_in - tn_target
    cod_needed = COD_PER_N_DENITRIFIED * nitrogen_to_denitrify
    cod_shortfall = max(cod_needed - cod, 0.0)
    phosphorus_to_remove = tp_in - tp_target
    ferric_mg_l = phosphorus_to_remove * FE_TO_P_MOLAR * FE_ATOMIC_MASS / P_ATOMIC_MASS
    plan: dict[str, Any] = {
        "flow_m3d": flow,
        "nitrogen_to_remove_mg_l": round(nitrogen_to_denitrify, 2),
        "cod_needed_mg_l": round(cod_needed, 1),
        "cod_shortfall_mg_l": round(cod_shortfall, 1),
        "carbon_as_cod_kg_per_day": round(nutrients._load_kg(flow, cod_shortfall), 1),
        "phosphorus_to_remove_mg_l": round(phosphorus_to_remove, 3),
        "ferric_iron_mg_l": round(ferric_mg_l, 2),
        "ferric_iron_kg_per_day": round(nutrients._load_kg(flow, ferric_mg_l), 1),
        "constants": {
            "cod_per_n_denitrified": COD_PER_N_DENITRIFIED,
            "fe_to_p_molar": FE_TO_P_MOLAR,
        },
    }
    if alkalinity_mg_l is not None and ammonia_mg_l is not None:
        alkalinity = specs.require_non_negative(alkalinity_mg_l, "alkalinity_mg_l")
        ammonia = specs.require_non_negative(ammonia_mg_l, "ammonia_mg_l")
        consumed = (
            nutrients.ALKALINITY_PER_N_OXIDISED * ammonia
            - nutrients.ALKALINITY_PER_N_DENITRIFIED * nitrogen_to_denitrify
        )
        residual = alkalinity - consumed
        plan["alkalinity_consumed_mg_l"] = round(consumed, 1)
        plan["residual_alkalinity_mg_l"] = round(residual, 1)
        plan["alkalinity_topup_mg_l"] = round(
            max(nutrients.MIN_RESIDUAL_ALKALINITY_MG_L - residual, 0.0), 1
        )
    return plan


def cold_weather_outlook(
    store: Store, plant_code: str, forecast_temperature_c: float
) -> dict[str, Any]:
    """Nitrification headroom at a forecast temperature.

    Uses the plant's own recorded days near the forecast
    temperature (within 2 C) rather than a generic rate model:
    if the works has never run that cold, the answer is partial.
    """
    plant = plants.get_plant(store, plant_code)
    temperature = specs.require_non_negative(forecast_temperature_c, "forecast_temperature_c")
    if temperature > 40.0:
        raise invalid("forecast_temperature_c", "must be between 0 and 40")
    days = nutrients.list_readings(store, str(plant["code"]))
    similar = [day for day in days if abs(float(day["temperature_c"]) - temperature) <= 2.0]
    ammonia_out = ranking.field_values(similar, "effluent_ammonia_mg_l")
    return {
        "plant_code": plant["code"],
        "forecast_temperature_c": temperature,
        "similar_days": len(similar),
        "mean_effluent_ammonia_mg_l": ranking.mean(ammonia_out, 2),
        "worst_effluent_ammonia_mg_l": round(max(ammonia_out), 2) if ammonia_out else None,
        "cold_risk_days": ranking.problem_days(similar, "cold_nitrification_risk"),
        "partial": not similar,
    }
