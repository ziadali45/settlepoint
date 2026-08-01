"""Pump optimisation runs: cheapest feasible duty/assist selection."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from settlepoint import pump_energy, pump_energy_curves, pump_tariffs, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def run_optimisation(
    store: Store,
    actor: str | None,
    code: str,
    station_code: str,
    run_on: str,
    target_flow_m3h: float,
    target_head_m: float,
    hours: float,
    wet_well_level_m: float,
    *,
    starts_this_hour: int = 0,
    tariff_code: str | None = None,
    hour: int | None = None,
) -> Row:
    """Recommend duty/assist selection and speed for a target duty.

    Every single pump and pair is evaluated; the baseline is the
    highest-energy feasible selection, so savings state what the
    recommendation avoids against the worst feasible alternative.
    Constraint breaches refuse loudly instead of recommending an
    infeasible operating point.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(run_on, "run_on").isoformat()
    flow = specs.require_positive(target_flow_m3h, "target_flow_m3h")
    head = specs.require_positive(target_head_m, "target_head_m")
    horizon = specs.require_positive_at_most(hours, "hours", 24.0)
    level = specs.require_non_negative(wet_well_level_m, "wet_well_level_m")
    starts = specs.require_non_negative_int(starts_this_hour, "starts_this_hour")
    checked_hour = specs.require_int_between(hour, "hour", 0, 23) if hour is not None else None
    with store.transaction():
        station = pump_energy.get_station(store, station_code)
        if station["status"] != "active":
            raise conflict(f"station {station['code']} is {station['status']}")
        if not float(station["min_flow_m3h"]) <= flow <= float(station["max_flow_m3h"]):
            raise invalid(
                "target_flow_m3h",
                f"outside station range {station['min_flow_m3h']:g}-{station['max_flow_m3h']:g}",
            )
        if head < float(station["static_head_m"]):
            raise invalid("target_head_m", "below the station static head")
        well = f"{station['wet_well_min_m']:g}-{station['wet_well_max_m']:g}"
        if not float(station["wet_well_min_m"]) <= level <= float(station["wet_well_max_m"]):
            raise invalid("wet_well_level_m", f"outside wet-well range {well}")
        if starts >= int(station["max_starts_per_hour"]):
            raise conflict(
                f"starts budget exhausted: {starts} of {station['max_starts_per_hour']} this hour"
            )
        if store.exists("pump_optimisation_runs", code):
            raise duplicate("pump optimisation run", code)
        tariff = pump_tariffs.select_tariff(store, str(station["code"]), tariff_code, checked_hour)
        candidates = pump_energy_curves.duty_candidates(store, str(station["code"]))
        combos = [(duty,) for duty in candidates] + list(combinations(candidates, 2))
        feasible = [
            result
            for combo in combos
            if (result := pump_energy_curves.evaluate_selection(combo, flow, head)) is not None
        ]
        if not feasible:
            raise conflict("no feasible duty/assist selection meets the target flow and head")
        best = min(feasible, key=lambda r: (r["power_kw"], len(r["codes"]), r["codes"]))
        baseline = max(feasible, key=lambda r: (r["power_kw"], r["codes"]))
        energy = float(best["power_kw"]) * horizon
        baseline_energy = float(baseline["power_kw"]) * horizon
        savings = baseline_energy - energy
        volume = flow * horizon
        millicents = int(tariff["price_millicents_per_kwh"])
        store.insert_row(
            "pump_optimisation_runs",
            {
                "code": code,
                "station_code": station["code"],
                "tariff_code": tariff["code"],
                "run_on": day,
                "target_flow_m3h": flow,
                "target_head_m": head,
                "hours": horizon,
                "wet_well_level_m": level,
                "starts_this_hour": starts,
                "speed_setpoint_pct": round(float(best["speed_pct"]), 2),
                "predicted_power_kw": round(float(best["power_kw"]), 3),
                "predicted_energy_kwh": round(energy, 3),
                "volume_m3": round(volume, 3),
                "specific_energy_kwh_per_m3": round(energy / volume, 6),
                "specific_energy_per_m_head": round(energy / volume / head, 6),
                "baseline_energy_kwh": round(baseline_energy, 3),
                "savings_kwh": round(savings, 3),
                "savings_cents": pump_energy_curves.energy_cents(savings, millicents),
                "energy_cost_cents": pump_energy_curves.energy_cents(energy, millicents),
                "verdict": "optimal" if savings > 0.001 else "already_optimal",
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        for selection in best["selections"]:
            store.execute(
                "INSERT INTO pump_run_selections (run_code, duty_code, role,"
                " speed_pct, flow_m3h, power_kw, efficiency_pct) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    code,
                    selection["duty_code"],
                    selection["role"],
                    selection["speed_pct"],
                    selection["flow_m3h"],
                    selection["power_kw"],
                    selection["efficiency_pct"],
                ),
            )
        store.audit(actor, "optimise", "pump_station", str(station["code"]), code)
    return get_run(store, code)


def get_run(store: Store, code: str) -> Row:
    row = store.query_one(
        "SELECT r.*, s.plant_code, t.name AS tariff_name,"
        " t.price_millicents_per_kwh FROM pump_optimisation_runs r"
        " JOIN pump_stations s ON s.code = r.station_code"
        " LEFT JOIN pump_tariff_windows t ON t.code = r.tariff_code WHERE r.code = ?",
        (specs.require_code(code),),
    )
    if row is None:
        raise not_found("pump optimisation run", specs.require_code(code))
    selections = store.query_all(
        "SELECT sel.*, d.asset_code FROM pump_run_selections sel"
        " JOIN pump_duty_points d ON d.code = sel.duty_code"
        " WHERE sel.run_code = ? ORDER BY sel.role, sel.duty_code",
        (row["code"],),
    )
    return {
        **row,
        "selections": selections,
        "recommended_duty_codes": [str(item["duty_code"]) for item in selections],
        "savings": specs.format_money(int(row["savings_cents"])),
        "energy_cost": specs.format_money(int(row["energy_cost_cents"])),
    }


def list_runs(
    store: Store,
    station_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Runs with selections, one joined query grouped in memory."""
    station = specs.optional_code(station_code, "station")
    rows = store.query_all(
        "SELECT r.*, s.plant_code, t.name AS tariff_name,"
        " t.price_millicents_per_kwh, sel.duty_code AS sel_duty_code,"
        " sel.role AS sel_role, sel.speed_pct AS sel_speed_pct,"
        " sel.flow_m3h AS sel_flow_m3h, sel.power_kw AS sel_power_kw,"
        " sel.efficiency_pct AS sel_efficiency_pct, d.asset_code AS sel_asset_code"
        " FROM pump_optimisation_runs r"
        " JOIN pump_stations s ON s.code = r.station_code"
        " LEFT JOIN pump_tariff_windows t ON t.code = r.tariff_code"
        " LEFT JOIN pump_run_selections sel ON sel.run_code = r.code"
        " LEFT JOIN pump_duty_points d ON d.code = sel.duty_code"
        " WHERE (? IS NULL OR r.station_code = ?)"
        " AND (? IS NULL OR r.run_on >= ?) AND (? IS NULL OR r.run_on <= ?)"
        " ORDER BY r.run_on DESC, r.code, sel.role, sel.duty_code",
        (station, station, *specs.optional_date_range(since, until)),
    )
    runs: dict[str, Row] = {}
    for row in rows:
        run = runs.setdefault(
            str(row["code"]),
            {key: value for key, value in row.items() if not key.startswith("sel_")}
            | {"selections": []},
        )
        if row["sel_duty_code"] is not None:
            run["selections"].append(
                {
                    "run_code": row["code"],
                    "duty_code": row["sel_duty_code"],
                    "asset_code": row["sel_asset_code"],
                    "role": row["sel_role"],
                    "speed_pct": row["sel_speed_pct"],
                    "flow_m3h": row["sel_flow_m3h"],
                    "power_kw": row["sel_power_kw"],
                    "efficiency_pct": row["sel_efficiency_pct"],
                }
            )
    for run in runs.values():
        run["recommended_duty_codes"] = [str(item["duty_code"]) for item in run["selections"]]
        run["savings"] = specs.format_money(int(run["savings_cents"]))
        run["energy_cost"] = specs.format_money(int(run["energy_cost_cents"]))
    return list(runs.values())
