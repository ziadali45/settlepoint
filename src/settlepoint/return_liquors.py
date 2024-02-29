"""Return liquor ammonia load and balancing.

Centrate and digester supernatant return a concentrated ammonia
load to the inlet, often a fifth or more of the works load in a
few percent of the flow. Recording each stream's flow and
strength against the influent load makes that recycle visible,
so dewatering hours and balance-tank use can be planned around
it instead of discovered in the effluent ammonia.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

MAX_RETURN_SHARE_PCT = 25.0
MAX_BALANCE_LEVEL_PCT = 90.0
STREAMS = (
    ("centrate", "centrate_flow_m3d", "centrate_ammonia_mg_l"),
    ("supernatant", "supernatant_flow_m3d", "supernatant_ammonia_mg_l"),
)


def _load_kg(flow_m3d: float, ammonia_mg_l: float | None) -> float | None:
    if ammonia_mg_l is None:
        return None
    return flow_m3d * ammonia_mg_l / 1000.0


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    stream_loads: dict[str, float | None] = {}
    for name, flow_key, ammonia_key in STREAMS:
        stream_loads[name] = _load_kg(float(row[flow_key]), row[ammonia_key])
    measured = [load for load in stream_loads.values() if load is not None]
    return_load = sum(measured) if measured else None
    return_flow = sum(float(row[flow_key]) for _, flow_key, _ in STREAMS) + float(
        row["thickener_liquor_flow_m3d"]
    )
    influent_load = None
    if row["influent_flow_m3d"] is not None:
        influent_load = _load_kg(float(row["influent_flow_m3d"]), row["influent_ammonia_mg_l"])
    share = (
        ranking.pct(return_load, influent_load)
        if return_load is not None and influent_load
        else None
    )
    problems: list[str] = []
    if share is not None and share > MAX_RETURN_SHARE_PCT:
        problems.append("return_ammonia_share_high")
    level = row["balance_tank_level_pct"]
    if level is not None and float(level) > MAX_BALANCE_LEVEL_PCT:
        problems.append("balance_tank_near_full")
    if return_flow > 0 and return_load is None:
        problems.append("return_strength_unmeasured")
    return {
        "centrate_ammonia_kg": (
            round(stream_loads["centrate"], 1) if stream_loads["centrate"] is not None else None
        ),
        "supernatant_ammonia_kg": (
            round(stream_loads["supernatant"], 1)
            if stream_loads["supernatant"] is not None
            else None
        ),
        "return_ammonia_kg": round(return_load, 1) if return_load is not None else None,
        "return_flow_m3d": round(return_flow, 1),
        "influent_ammonia_kg": (round(influent_load, 1) if influent_load is not None else None),
        "return_share_pct": share,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    *,
    centrate_flow_m3d: float = 0.0,
    centrate_ammonia_mg_l: float | None = None,
    supernatant_flow_m3d: float = 0.0,
    supernatant_ammonia_mg_l: float | None = None,
    thickener_liquor_flow_m3d: float = 0.0,
    thickener_liquor_tss_mg_l: float | None = None,
    influent_flow_m3d: float | None = None,
    influent_ammonia_mg_l: float | None = None,
    balance_tank_level_pct: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "centrate_flow_m3d": specs.require_non_negative(centrate_flow_m3d, "centrate_flow_m3d"),
        "supernatant_flow_m3d": specs.require_non_negative(
            supernatant_flow_m3d, "supernatant_flow_m3d"
        ),
        "thickener_liquor_flow_m3d": specs.require_non_negative(
            thickener_liquor_flow_m3d, "thickener_liquor_flow_m3d"
        ),
    }
    values.update(
        specs.optional_non_negative(
            {
                "centrate_ammonia_mg_l": centrate_ammonia_mg_l,
                "supernatant_ammonia_mg_l": supernatant_ammonia_mg_l,
                "thickener_liquor_tss_mg_l": thickener_liquor_tss_mg_l,
                "influent_flow_m3d": influent_flow_m3d,
                "influent_ammonia_mg_l": influent_ammonia_mg_l,
                "balance_tank_level_pct": balance_tank_level_pct,
            }
        )
    )
    level = values["balance_tank_level_pct"]
    if level is not None and level > 100.0:
        raise invalid("balance_tank_level_pct", "must be at most 100")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "return_liquor_readings",
            "return liquor reading",
            str(plant["code"]),
            "read_on",
            day,
            values,
        )
        store.audit(actor, "record", "return_liquors", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    return ranking.list_daily_verdicts(
        store, "return_liquor_readings", _verdict, plant_code, since, until
    )
