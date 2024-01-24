"""Sludge age, MLSS inventory and wasting control.

Solids retention time is the master variable of activated
sludge: too short washes out nitrifiers, too long wastes
aeration and invites filamentous bulking. SRT here is computed
the honest way, inventory divided by all solids leaving
(wasted plus effluent), with F:M ratio, volatile fraction and
SVI alongside so a wasting decision sees its consequences.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

MIN_SRT_NITRIFICATION_DAYS = 8.0
MAX_SRT_DAYS = 30.0
SVI_BULKING_ML_G = 150.0
FM_LOW = 0.05
FM_HIGH = 0.5


def _solids_kg(flow_m3d: float, concentration_mg_l: float) -> float:
    return flow_m3d * concentration_mg_l / 1000.0


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    inventory = _solids_kg(float(row["basin_volume_m3"]), float(row["mlss_mg_l"]))
    waste_solids = row["waste_solids_mg_l"]
    wasted = _solids_kg(
        float(row["waste_flow_m3d"]),
        float(waste_solids) if waste_solids is not None else float(row["mlss_mg_l"]),
    )
    effluent_tss = row["effluent_tss_mg_l"]
    effluent_loss = (
        _solids_kg(float(row["effluent_flow_m3d"]), float(effluent_tss))
        if effluent_tss is not None
        else 0.0
    )
    leaving = wasted + effluent_loss
    srt = inventory / leaving if leaving else None
    mlvss = row["mlvss_mg_l"]
    volatile_inventory = (
        _solids_kg(float(row["basin_volume_m3"]), float(mlvss)) if mlvss is not None else None
    )
    bod = row["influent_bod_kg"]
    fm = float(bod) / volatile_inventory if bod is not None and volatile_inventory else None
    problems: list[str] = []
    if srt is not None and srt < MIN_SRT_NITRIFICATION_DAYS:
        problems.append("srt_below_nitrification_minimum")
    if srt is not None and srt > MAX_SRT_DAYS:
        problems.append("srt_excessive")
    svi = row["svi_ml_g"]
    if svi is not None and float(svi) > SVI_BULKING_ML_G:
        problems.append("bulking_risk_svi_high")
    if fm is not None and fm < FM_LOW:
        problems.append("food_to_mass_low")
    if fm is not None and fm > FM_HIGH:
        problems.append("food_to_mass_high")
    return {
        "solids_inventory_kg": round(inventory, 1),
        "wasted_solids_kg": round(wasted, 1),
        "effluent_solids_kg": round(effluent_loss, 1),
        "srt_days": round(srt, 2) if srt is not None else None,
        "volatile_fraction_pct": ranking.pct(float(mlvss), float(row["mlss_mg_l"]))
        if mlvss is not None
        else None,
        "food_to_mass_ratio": round(fm, 3) if fm is not None else None,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    basin_volume_m3: float,
    mlss_mg_l: float,
    waste_flow_m3d: float,
    effluent_flow_m3d: float,
    *,
    mlvss_mg_l: float | None = None,
    waste_solids_mg_l: float | None = None,
    effluent_tss_mg_l: float | None = None,
    influent_bod_kg: float | None = None,
    ras_flow_m3d: float | None = None,
    ras_solids_mg_l: float | None = None,
    svi_ml_g: float | None = None,
    temperature_c: float = 15.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "basin_volume_m3": specs.require_positive(basin_volume_m3, "basin_volume_m3"),
        "mlss_mg_l": specs.require_non_negative(mlss_mg_l, "mlss_mg_l"),
        "waste_flow_m3d": specs.require_non_negative(waste_flow_m3d, "waste_flow_m3d"),
        "effluent_flow_m3d": specs.require_non_negative(effluent_flow_m3d, "effluent_flow_m3d"),
    }
    if mlvss_mg_l is not None and mlvss_mg_l > values["mlss_mg_l"]:
        raise invalid("mlvss_mg_l", "volatile solids are part of MLSS")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    optional = {
        "mlvss_mg_l": mlvss_mg_l,
        "waste_solids_mg_l": waste_solids_mg_l,
        "effluent_tss_mg_l": effluent_tss_mg_l,
        "influent_bod_kg": influent_bod_kg,
        "ras_flow_m3d": ras_flow_m3d,
        "ras_solids_mg_l": ras_solids_mg_l,
        "svi_ml_g": svi_ml_g,
    }
    for name, value in optional.items():
        values[name] = None if value is None else specs.require_non_negative(value, name)
    values["temperature_c"] = temperature
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "sludge_age_readings", "sludge age reading", str(plant["code"]), "read_on", day, values
        )
        store.audit(actor, "record", "sludge_age", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    return ranking.list_daily_verdicts(
        store, "sludge_age_readings", _verdict, plant_code, since, until
    )
