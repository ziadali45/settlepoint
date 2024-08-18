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

from settlepoint import sludge, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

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


def _pct(value: float, field: str, *, positive: bool = False) -> float:
    checked = (
        specs.require_positive(value, field)
        if positive
        else specs.require_non_negative(value, field)
    )
    if checked > 100.0:
        raise invalid(field, "must not exceed 100")
    return checked


def record_sample(
    store: Store,
    actor: str | None,
    code: str,
    batch_code: str,
    sampled_on: str,
    route: str,
    dry_solids_pct: float,
    volatile_solids_pct: float,
    e_coli_cfu_per_g_ds: float,
    cadmium_mg_kg_ds: float,
    lead_mg_kg_ds: float,
    zinc_mg_kg_ds: float,
    copper_mg_kg_ds: float,
    nickel_mg_kg_ds: float,
    mercury_mg_kg_ds: float,
    nitrogen_pct_ds: float,
    phosphorus_pct_ds: float,
    *,
    vs_reduction_pct: float | None = None,
    salmonella_detected: bool = False,
    sample_kind: str = "initial",
    supersedes_code: str | None = None,
    note: str = "",
) -> Row:
    """Record one QA sample; a retest must supersede a non-pass sample."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(sampled_on, "sampled_on")
    route = specs.require_choice(route, specs.DISPOSAL_ROUTES, "route")
    kind = specs.require_choice(sample_kind, SAMPLE_KINDS, "sample_kind")
    measurements = {
        "dry_solids_pct": _pct(dry_solids_pct, "dry_solids_pct", positive=True),
        "volatile_solids_pct": _pct(volatile_solids_pct, "volatile_solids_pct"),
        "e_coli_cfu_per_g_ds": specs.require_non_negative(
            e_coli_cfu_per_g_ds, "e_coli_cfu_per_g_ds"
        ),
        "cadmium_mg_kg_ds": specs.require_non_negative(cadmium_mg_kg_ds, "cadmium_mg_kg_ds"),
        "lead_mg_kg_ds": specs.require_non_negative(lead_mg_kg_ds, "lead_mg_kg_ds"),
        "zinc_mg_kg_ds": specs.require_non_negative(zinc_mg_kg_ds, "zinc_mg_kg_ds"),
        "copper_mg_kg_ds": specs.require_non_negative(copper_mg_kg_ds, "copper_mg_kg_ds"),
        "nickel_mg_kg_ds": specs.require_non_negative(nickel_mg_kg_ds, "nickel_mg_kg_ds"),
        "mercury_mg_kg_ds": specs.require_non_negative(mercury_mg_kg_ds, "mercury_mg_kg_ds"),
        "nitrogen_pct_ds": _pct(nitrogen_pct_ds, "nitrogen_pct_ds"),
        "phosphorus_pct_ds": _pct(phosphorus_pct_ds, "phosphorus_pct_ds"),
        "vs_reduction_pct": _pct(vs_reduction_pct, "vs_reduction_pct")
        if vs_reduction_pct is not None
        else None,
    }
    if not isinstance(salmonella_detected, bool):
        raise invalid("salmonella_detected", "must be true or false")
    if kind == "initial" and supersedes_code:
        raise invalid("supersedes_code", "only a retest supersedes an earlier sample")
    if kind == "retest" and not supersedes_code:
        raise invalid("supersedes_code", "a retest must name the sample it supersedes")
    note = specs.optional_text(note, "note")
    with store.transaction():
        batch = sludge.get_sludge_batch(store, batch_code)
        if batch["status"] in ("disposed", "rejected"):
            raise conflict(f"batch {batch['code']} is {batch['status']}; QA sampling is closed")
        if day < specs.parse_date(str(batch["produced_on"]), "produced_on"):
            raise invalid("sampled_on", "must not precede the batch produced_on")
        if store.exists("biosolids_qa_samples", code):
            raise duplicate("biosolids QA sample", code)
        supersedes = None
        if supersedes_code:
            earlier = get_sample_row(store, supersedes_code)
            if earlier["batch_code"] != batch["code"]:
                raise invalid("supersedes_code", "belongs to a different batch")
            if sample_verdict(earlier)["verdict"] == "pass":
                raise conflict(f"sample {earlier['code']} passed; no retest is needed")
            if day < specs.parse_date(str(earlier["sampled_on"]), "sampled_on"):
                raise invalid("sampled_on", "a retest must not precede the sample it supersedes")
            supersedes = str(earlier["code"])
        columns = ", ".join(measurements)
        marks = ", ".join("?" for _ in measurements)
        store.execute(
            "INSERT INTO biosolids_qa_samples (code, batch_code, plant_code, sampled_on,"
            f" route, sample_kind, supersedes_code, {columns}, salmonella_detected, note,"
            f" created_at) VALUES (?, ?, ?, ?, ?, ?, ?, {marks}, ?, ?, ?)",
            (
                code,
                batch["code"],
                batch["plant_code"],
                day.isoformat(),
                route,
                kind,
                supersedes,
                *measurements.values(),
                int(salmonella_detected),
                note,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "biosolids_qa_sample", code, str(batch["code"]))
    return get_sample(store, code)


def get_sample_row(store: Store, code: str) -> Row:
    return store.fetch_code("biosolids_qa_samples", "biosolids QA sample", code)


def get_sample(store: Store, code: str) -> Row:
    row = get_sample_row(store, code)
    return {**row, **sample_verdict(row)}
