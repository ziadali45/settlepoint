"""Nutrient removal process control: nitrogen, phosphorus, alkalinity.

Biological nutrient removal fails quietly: cold liquor slows
nitrification, a low carbon-to-nitrogen ratio starves
denitrification, and alkalinity consumed by nitrification
(7.14 mg as CaCO3 per mg ammonia-N oxidised, half returned by
denitrification at 3.57) can crash pH before effluent ammonia
moves. Daily influent/effluent pairs are judged against the
plant target in force that day, with the stated stoichiometric
constants named in the output rather than buried.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

ALKALINITY_PER_N_OXIDISED = 7.14
ALKALINITY_PER_N_DENITRIFIED = 3.57
MIN_COD_TO_TN = 4.0
COLD_NITRIFICATION_C = 12.0
MIN_RESIDUAL_ALKALINITY_MG_L = 50.0
# Ferric iron to phosphorus molar ratio for chemical P removal.
FE_TO_P_MOLAR = 1.5
FE_ATOMIC_MASS = 55.85
P_ATOMIC_MASS = 30.97
# COD needed per mg nitrate-N denitrified, practical with yield.
COD_PER_N_DENITRIFIED = 4.5


def set_target(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    effective_from: str,
    tn_limit_mg_l: float,
    tp_limit_mg_l: float,
    ammonia_limit_mg_l: float,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Record the effluent nutrient limits in force from a date."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    limits = {
        "tn_limit_mg_l": specs.require_positive(tn_limit_mg_l, "tn_limit_mg_l"),
        "tp_limit_mg_l": specs.require_positive(tp_limit_mg_l, "tp_limit_mg_l"),
        "ammonia_limit_mg_l": specs.require_positive(ammonia_limit_mg_l, "ammonia_limit_mg_l"),
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("nutrient_targets", code):
            raise duplicate("nutrient target", code)
        store.execute(
            "INSERT INTO nutrient_targets (code, plant_code, effective_from,"
            " tn_limit_mg_l, tp_limit_mg_l, ammonia_limit_mg_l, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                day,
                limits["tn_limit_mg_l"],
                limits["tp_limit_mg_l"],
                limits["ammonia_limit_mg_l"],
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "nutrient_target", code, str(plant["code"]))
    return store.fetch_code("nutrient_targets", "nutrient target", code)


def list_targets(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM nutrient_targets WHERE (? IS NULL OR plant_code = ?)"
        " ORDER BY plant_code, effective_from, code",
        (plant, plant),
    )


def target_on(store: Store, plant_code: str, day: str) -> dict[str, Any] | None:
    """The target in force on a day: latest effective on or before it."""
    return store.query_one(
        "SELECT * FROM nutrient_targets WHERE plant_code = ? AND effective_from <= ?"
        " ORDER BY effective_from DESC, code DESC LIMIT 1",
        (plant_code, day),
    )


def _load_kg(flow_m3d: float, concentration_mg_l: float) -> float:
    return flow_m3d * concentration_mg_l / 1000.0


def _verdict(row: dict[str, Any], target: dict[str, Any] | None) -> dict[str, Any]:
    flow = float(row["flow_m3d"])
    tn_in, tn_out = float(row["influent_tn_mg_l"]), float(row["effluent_tn_mg_l"])
    nh3_in = float(row["influent_ammonia_mg_l"])
    nh3_out = float(row["effluent_ammonia_mg_l"])
    tp_in, tp_out = float(row["influent_tp_mg_l"]), float(row["effluent_tp_mg_l"])
    oxidised = max(nh3_in - nh3_out, 0.0)
    denitrified = max(tn_in - tn_out - 0.0, 0.0)
    alkalinity_used = (
        ALKALINITY_PER_N_OXIDISED * oxidised - ALKALINITY_PER_N_DENITRIFIED * denitrified
    )
    problems: list[str] = []
    if target is not None:
        if tn_out > float(target["tn_limit_mg_l"]):
            problems.append("effluent_tn_above_target")
        if tp_out > float(target["tp_limit_mg_l"]):
            problems.append("effluent_tp_above_target")
        if nh3_out > float(target["ammonia_limit_mg_l"]):
            problems.append("effluent_ammonia_above_target")
    cod = row["influent_cod_mg_l"]
    cod_to_tn = float(cod) / tn_in if cod is not None and tn_in else None
    if cod_to_tn is not None and cod_to_tn < MIN_COD_TO_TN:
        problems.append("carbon_limited_denitrification")
    alkalinity = row["alkalinity_mg_l"]
    residual_alkalinity = float(alkalinity) - alkalinity_used if alkalinity is not None else None
    if residual_alkalinity is not None and residual_alkalinity < MIN_RESIDUAL_ALKALINITY_MG_L:
        problems.append("residual_alkalinity_low")
    if float(row["temperature_c"]) < COLD_NITRIFICATION_C and nh3_out > 1.0:
        problems.append("cold_nitrification_risk")
    anoxic_do = row["anoxic_do_mg_l"]
    if anoxic_do is not None and float(anoxic_do) > 0.5:
        problems.append("anoxic_zone_aerated")
    return {
        "tn_removal_pct": ranking.pct(tn_in - tn_out, tn_in),
        "tp_removal_pct": ranking.pct(tp_in - tp_out, tp_in),
        "ammonia_removal_pct": ranking.pct(nh3_in - nh3_out, nh3_in),
        "tn_removed_kg": round(_load_kg(flow, tn_in - tn_out), 2),
        "tp_removed_kg": round(_load_kg(flow, tp_in - tp_out), 3),
        "effluent_tn_kg": round(_load_kg(flow, tn_out), 2),
        "cod_to_tn_ratio": round(cod_to_tn, 2) if cod_to_tn is not None else None,
        "alkalinity_consumed_mg_l": round(alkalinity_used, 1),
        "residual_alkalinity_mg_l": round(residual_alkalinity, 1)
        if residual_alkalinity is not None
        else None,
        "target_code": target["code"] if target else None,
        "problems": problems,
        "compliant": not problems,
    }
