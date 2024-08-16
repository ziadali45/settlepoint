"""Biosolids batch quality assurance against disposal-route limits.

Each sample measures pathogens, metals, nutrients, dry solids and
stability for one sludge batch, and is judged against the limits
of its intended disposal route. Land application and composting
carry the strict pollutant-concentration metal limits and a
pathogen bar; landfill and other routes carry ceiling limits.
The verdict is worst-parameter logic: any failure fails the
batch, a parameter within ten percent of its limit makes it
conditional, and the parameter closest to (or furthest past) its
limit is named. Nothing is averaged away, and a missing volatile
solids reduction where the route requires stability is
conditional rather than silently passed.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs

Row = dict[str, Any]
SAMPLE_KINDS = ("initial", "retest")
CONDITIONAL_RATIO = 0.9
_STATE_RANK = {"pass": 0, "not_assessed": 0, "conditional": 1, "fail": 2}

# route -> parameter -> (kind, limit); kind is "max" or "min".
ROUTE_LIMITS: dict[str, dict[str, tuple[str, float]]] = {
    "land_application": {
        "dry_solids_pct": ("min", 18.0),
        "volatile_solids_pct": ("max", 75.0),
        "vs_reduction_pct": ("min", 38.0),
        "e_coli_cfu_per_g_ds": ("max", 1000.0),
        "salmonella_detected": ("max", 0.0),
        "cadmium_mg_kg_ds": ("max", 39.0),
        "lead_mg_kg_ds": ("max", 300.0),
        "zinc_mg_kg_ds": ("max", 2800.0),
        "copper_mg_kg_ds": ("max", 1500.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 17.0),
    },
    "composting": {
        "dry_solids_pct": ("min", 40.0),
        "volatile_solids_pct": ("max", 65.0),
        "vs_reduction_pct": ("min", 38.0),
        "e_coli_cfu_per_g_ds": ("max", 1000.0),
        "salmonella_detected": ("max", 0.0),
        "cadmium_mg_kg_ds": ("max", 39.0),
        "lead_mg_kg_ds": ("max", 300.0),
        "zinc_mg_kg_ds": ("max", 2800.0),
        "copper_mg_kg_ds": ("max", 1500.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 17.0),
    },
    "incineration": {
        "dry_solids_pct": ("min", 25.0),
        "cadmium_mg_kg_ds": ("max", 85.0),
        "lead_mg_kg_ds": ("max", 840.0),
        "zinc_mg_kg_ds": ("max", 7500.0),
        "copper_mg_kg_ds": ("max", 4300.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 57.0),
    },
    "landfill": {
        "dry_solids_pct": ("min", 20.0),
        "volatile_solids_pct": ("max", 75.0),
        "e_coli_cfu_per_g_ds": ("max", 2000000.0),
        "cadmium_mg_kg_ds": ("max", 85.0),
        "lead_mg_kg_ds": ("max", 840.0),
        "zinc_mg_kg_ds": ("max", 7500.0),
        "copper_mg_kg_ds": ("max", 4300.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 57.0),
    },
    "external_digestion": {
        "dry_solids_pct": ("min", 3.0),
        "e_coli_cfu_per_g_ds": ("max", 2000000.0),
        "cadmium_mg_kg_ds": ("max", 39.0),
        "lead_mg_kg_ds": ("max", 300.0),
        "zinc_mg_kg_ds": ("max", 2800.0),
        "copper_mg_kg_ds": ("max", 1500.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 17.0),
    },
    "other": {
        "dry_solids_pct": ("min", 10.0),
        "volatile_solids_pct": ("max", 85.0),
        "e_coli_cfu_per_g_ds": ("max", 2000000.0),
        "cadmium_mg_kg_ds": ("max", 85.0),
        "lead_mg_kg_ds": ("max", 840.0),
        "zinc_mg_kg_ds": ("max", 7500.0),
        "copper_mg_kg_ds": ("max", 4300.0),
        "nickel_mg_kg_ds": ("max", 420.0),
        "mercury_mg_kg_ds": ("max", 57.0),
    },
}


def route_limits(route: str) -> Row:
    """The limit table one disposal route is judged against."""
    checked = specs.require_choice(route, specs.DISPOSAL_ROUTES, "route")
    return {
        "route": checked,
        "conditional_ratio": CONDITIONAL_RATIO,
        "limits": [
            {"parameter": parameter, "kind": kind, "limit": limit}
            for parameter, (kind, limit) in ROUTE_LIMITS[checked].items()
        ],
    }


def _assess(parameter: str, value: float | None, kind: str, limit: float) -> Row:
    if value is None:
        return {
            "parameter": parameter,
            "value": None,
            "kind": kind,
            "limit": limit,
            "ratio_to_limit": None,
            "state": "conditional",
        }
    if kind == "max":
        ratio = value / limit if limit > 0 else (None if value == 0 else float("inf"))
    else:
        ratio = limit / value if value > 0 else float("inf")
    if ratio is not None and ratio > 1.0:
        state = "fail"
    elif ratio is not None and ratio >= CONDITIONAL_RATIO:
        state = "conditional"
    else:
        state = "pass"
    return {
        "parameter": parameter,
        "value": value,
        "kind": kind,
        "limit": limit,
        "ratio_to_limit": round(ratio, 4) if ratio is not None and ratio != float("inf") else None,
        "state": state,
    }


def sample_verdict(row: Row, route: str | None = None) -> Row:
    """Worst-parameter verdict of one sample against a route."""
    checked = specs.require_choice(route or str(row["route"]), specs.DISPOSAL_ROUTES, "route")
    assessments = [
        _assess(parameter, None if row[parameter] is None else float(row[parameter]), kind, limit)
        for parameter, (kind, limit) in ROUTE_LIMITS[checked].items()
    ]
    failed = [a["parameter"] for a in assessments if a["state"] == "fail"]
    conditional = [a["parameter"] for a in assessments if a["state"] == "conditional"]
    verdict = "fail" if failed else "conditional" if conditional else "pass"
    worst = max(
        assessments, key=lambda a: (_STATE_RANK[str(a["state"])], a["ratio_to_limit"] or 0.0)
    )
    return {
        "assessed_route": checked,
        "verdict": verdict,
        "worst_parameter": worst["parameter"],
        "worst_ratio_to_limit": worst["ratio_to_limit"],
        "failed_parameters": failed,
        "conditional_parameters": conditional,
        "assessments": assessments,
        "nitrogen_kg_per_dry_tonne": round(float(row["nitrogen_pct_ds"]) * 10.0, 3),
        "phosphorus_kg_per_dry_tonne": round(float(row["phosphorus_pct_ds"]) * 10.0, 3),
    }
