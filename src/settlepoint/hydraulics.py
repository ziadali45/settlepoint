"""Hydraulic capacity: what the pipes and plants can actually carry.

Pipe capacity uses Manning's equation for a circular pipe flowing
full: Q = (1/n) * A * R^(2/3) * S^(1/2), with gradient from manhole
invert levels and roughness by material. Full-bore capacity is the
conventional design reference; velocities below the self-cleansing
threshold flag deposition risk, and utilisation compares capacity
with the catchment's dry-weather flow estimate from population
equivalent. Plant scenarios project flow growth against design and
in-service unit capacity so headroom is a number, not a hope.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.network import get_catchment
from settlepoint.network_assets import get_pipe, list_pipes
from settlepoint.plants import get_plant, plant_capacity
from settlepoint.store import Store

# Manning roughness coefficients by pipe material (typical textbook
# values for sewers in service, not new-pipe laboratory figures).
ROUGHNESS_N: dict[str, float] = {
    "clay": 0.013,
    "concrete": 0.013,
    "pvc": 0.009,
    "hdpe": 0.009,
    "cast_iron": 0.014,
    "steel": 0.012,
    "brick": 0.015,
    "other": 0.013,
}

SELF_CLEANSING_VELOCITY_MS = 0.75
# Litres per person per day used for dry-weather flow estimates.
PER_CAPITA_FLOW_L_D = 150.0
# Peak dry-weather flow factor over average DWF.
PEAK_FACTOR = 3.0


def manning_full_bore(
    diameter_mm: int, gradient_pct: float, roughness_n: float
) -> dict[str, float]:
    """Full-bore capacity and velocity for a circular pipe."""
    if diameter_mm <= 0:
        raise invalid("diameter_mm", "must be positive")
    gradient = specs.require_positive(gradient_pct, "gradient_pct") / 100.0
    roughness = specs.require_positive(roughness_n, "roughness_n")
    diameter_m = diameter_mm / 1000.0
    area_m2 = math.pi * diameter_m**2 / 4.0
    hydraulic_radius_m = diameter_m / 4.0
    velocity = (1.0 / roughness) * hydraulic_radius_m ** (2.0 / 3.0) * math.sqrt(gradient)
    flow_m3s = velocity * area_m2
    return {
        "area_m2": round(area_m2, 6),
        "hydraulic_radius_m": round(hydraulic_radius_m, 6),
        "velocity_ms": round(velocity, 4),
        "capacity_m3s": round(flow_m3s, 6),
        "capacity_m3d": round(flow_m3s * 86400.0, 2),
        "capacity_l_s": round(flow_m3s * 1000.0, 3),
    }


def pipe_capacity(store: Store, pipe_code: str) -> dict[str, Any]:
    """Capacity of one recorded pipe from its levels and material."""
    pipe = get_pipe(store, pipe_code)
    roughness = ROUGHNESS_N[str(pipe["material"])]
    hydraulics = manning_full_bore(int(pipe["diameter_mm"]), float(pipe["gradient_pct"]), roughness)
    return {
        "pipe_code": pipe["code"],
        "catchment_code": pipe["catchment_code"],
        "diameter_mm": pipe["diameter_mm"],
        "length_m": pipe["length_m"],
        "material": pipe["material"],
        "roughness_n": roughness,
        "gradient_pct": pipe["gradient_pct"],
        "fall_m": pipe["fall_m"],
        "flat": pipe["flat"],
        "status": pipe["status"],
        **hydraulics,
        "self_cleansing": hydraulics["velocity_ms"] >= SELF_CLEANSING_VELOCITY_MS,
    }


def catchment_capacity(store: Store, catchment_code: str) -> dict[str, Any]:
    """Pipe capacities against the catchment's estimated peak DWF.

    The bottleneck is the smallest in-service capacity; utilisation
    above 100% at peak DWF means surcharge before any rain arrives.
    """
    catchment = get_catchment(store, catchment_code)
    pipes = [
        pipe_capacity(store, str(pipe["code"]))
        for pipe in list_pipes(store, str(catchment["code"]), status="in_service")
    ]
    population = int(catchment["population_equivalent"])
    average_dwf_m3d = population * PER_CAPITA_FLOW_L_D / 1000.0
    peak_dwf_m3d = average_dwf_m3d * PEAK_FACTOR
    bottleneck = min(pipes, key=lambda pipe: pipe["capacity_m3d"]) if pipes else None
    for pipe in pipes:
        pipe["peak_utilisation_pct"] = (
            round(100.0 * peak_dwf_m3d / float(pipe["capacity_m3d"]), 2)
            if pipe["capacity_m3d"]
            else None
        )
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "population_equivalent": population,
        "average_dwf_m3d": round(average_dwf_m3d, 2),
        "peak_dwf_m3d": round(peak_dwf_m3d, 2),
        "in_service_pipes": len(pipes),
        "pipes": sorted(pipes, key=lambda pipe: float(pipe["capacity_m3d"])),
        "bottleneck_pipe": bottleneck["pipe_code"] if bottleneck else None,
        "bottleneck_capacity_m3d": bottleneck["capacity_m3d"] if bottleneck else None,
        "bottleneck_utilisation_pct": bottleneck["peak_utilisation_pct"] if bottleneck else None,
        "surcharged_at_peak_dwf": bool(
            bottleneck and float(bottleneck["capacity_m3d"]) < peak_dwf_m3d
        ),
        "flat_pipes": sum(1 for pipe in pipes if pipe["flat"]),
        "below_self_cleansing": sum(1 for pipe in pipes if not pipe["self_cleansing"]),
        "partial": population == 0 or not pipes,
    }


def plant_headroom(
    store: Store,
    plant_code: str,
    *,
    growth_pct_per_year: float = 0.0,
    horizon_years: int = 10,
    peak_factor: float = 1.0,
) -> dict[str, Any]:
    """Years of headroom before average flow reaches effective capacity.

    Effective capacity is the smaller of design flow and in-service
    unit bottleneck. Current load is the mean of recorded flow days;
    with no readings the catchment population estimate is used and the
    result is flagged partial.
    """
    plant = get_plant(store, plant_code)
    growth = specs.require_non_negative(growth_pct_per_year, "growth_pct_per_year")
    if growth > 50:
        raise invalid("growth_pct_per_year", "must not exceed 50")
    if horizon_years < 1 or horizon_years > 50:
        raise invalid("horizon_years", "must be between 1 and 50")
    peak = specs.require_positive(peak_factor, "peak_factor")
    capacity = plant_capacity(store, str(plant["code"]))
    design = float(plant["design_flow_m3d"])
    bottleneck = float(capacity.get("bottleneck_m3d") or design)
    effective = min(design, bottleneck) if bottleneck else design
    flow = store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(AVG(flow_m3), 0) AS mean_flow,"
        " COALESCE(MAX(flow_m3), 0) AS peak_flow FROM flow_readings"
        " WHERE plant_code = ?",
        (plant["code"],),
    )
    recorded_days = int(flow["days"])
    if recorded_days:
        current = float(flow["mean_flow"])
        basis = "recorded_flow"
    else:
        population = store.query_one_required(
            "SELECT COALESCE(SUM(population_equivalent), 0) AS pe FROM catchments"
            " WHERE plant_code = ? AND status = 'active'",
            (plant["code"],),
        )
        current = int(population["pe"]) * PER_CAPITA_FLOW_L_D / 1000.0
        basis = "population_estimate"
    scenarios = []
    years_to_capacity: int | None = None
    for year in range(horizon_years + 1):
        projected = current * (1.0 + growth / 100.0) ** year * peak
        utilisation = 100.0 * projected / effective if effective else 0.0
        if years_to_capacity is None and projected >= effective:
            years_to_capacity = year
        scenarios.append(
            {
                "year_offset": year,
                "projected_flow_m3d": round(projected, 2),
                "utilisation_pct": round(utilisation, 2),
                "headroom_m3d": round(effective - projected, 2),
            }
        )
    return {
        "plant_code": plant["code"],
        "design_flow_m3d": design,
        "bottleneck_m3d": bottleneck,
        "effective_capacity_m3d": effective,
        "current_flow_m3d": round(current, 2),
        "basis": basis,
        "recorded_flow_days": recorded_days,
        "peak_recorded_flow_m3d": float(flow["peak_flow"]),
        "growth_pct_per_year": growth,
        "peak_factor": peak,
        "horizon_years": horizon_years,
        "years_to_capacity": years_to_capacity,
        "already_over_capacity": current * peak >= effective,
        "scenarios": scenarios,
        "partial": basis != "recorded_flow",
    }
