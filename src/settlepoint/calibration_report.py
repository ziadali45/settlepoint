"""Calibration reporting across pipes, materials and catchments.

``calibration`` records observations and judges one pipe; this
module pools them by material and catchment and ranks the worst
pipes for the next survey crew.
"""

from __future__ import annotations

from typing import Any

from settlepoint import hydraulics, ranking, specs
from settlepoint.calibration import (
    MIN_BASIS_OBSERVATIONS,
    MIN_COVERAGE_PCT,
    OBSERVATION_SELECT,
    RMSE_CEILING_PCT,
    STALE_AFTER_DAYS,
    error_stats,
    suggested_factor,
)
from settlepoint.errors import invalid
from settlepoint.network import get_catchment, list_catchments
from settlepoint.store import Store


def _grouped(rows: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row[key]), []).append(row)
    return groups


def _scoped_rows(store: Store, catchment: str | None) -> list[dict[str, Any]]:
    return store.query_all(
        OBSERVATION_SELECT + " WHERE (? IS NULL OR p.catchment_code = ?)", (catchment, catchment)
    )


def _breakdown_result(
    catchment: str | None, key: str, entries: list[dict[str, Any]]
) -> dict[str, Any]:
    entries.sort(key=lambda entry: -(entry["rmse_pct"] or 0.0))
    return {
        "catchment_code": catchment,
        key: entries,
        "partial": not entries or any(entry["partial"] for entry in entries),
    }


def _pooled(group: list[dict[str, Any]]) -> dict[str, Any]:
    """Pipe count, error stats and evidence flag for one pooled group."""
    return {
        "pipes": len({str(row["pipe_code"]) for row in group}),
        **error_stats(group),
        "partial": len(group) < MIN_BASIS_OBSERVATIONS,
    }


def material_cohorts(store: Store, catchment_code: str | None = None) -> dict[str, Any]:
    """Error pooled by material: a biased cohort indicts the table value."""
    catchment = specs.optional_code(catchment_code, "catchment")
    cohorts = []
    for material, group in sorted(_grouped(_scoped_rows(store, catchment), "material").items()):
        factor = suggested_factor(group)
        base_n = hydraulics.ROUGHNESS_N[material]
        cohorts.append(
            {
                "material": material,
                **_pooled(group),
                "base_roughness_n": base_n,
                "suggested_factor": factor,
                "suggested_roughness_n": round(base_n * factor, 5) if factor else None,
            }
        )
    return _breakdown_result(catchment, "cohorts", cohorts)


def catchment_status(store: Store, catchment_code: str, as_of: str | None = None) -> dict[str, Any]:
    """Calibrated needs coverage, recency and RMSE; else reasons are named."""
    catchment = get_catchment(store, catchment_code)
    day = specs.as_of_day(as_of)
    rows = store.query_all(
        OBSERVATION_SELECT + " WHERE p.catchment_code = ? ORDER BY o.observed_on",
        (catchment["code"],),
    )
    in_service = int(
        store.query_one_required(
            "SELECT COUNT(*) AS n FROM pipe_segments"
            " WHERE catchment_code = ? AND status = 'in_service'",
            (catchment["code"],),
        )["n"]
    )
    observed_pipes = len({str(row["pipe_code"]) for row in rows})
    coverage = ranking.pct(observed_pipes, in_service)
    latest = str(rows[-1]["observed_on"]) if rows else None
    age_days = (day - specs.parse_date(latest, "observed_on")).days if latest else None
    stats = error_stats(rows)
    reasons: list[str] = []
    if not rows:
        reasons.append("no_observations")
    if coverage is not None and coverage < MIN_COVERAGE_PCT:
        reasons.append("coverage_below_half_of_pipes")
    if age_days is not None and age_days > STALE_AFTER_DAYS:
        reasons.append("latest_observation_over_a_year_old")
    if stats["rmse_pct"] is not None and float(stats["rmse_pct"]) > RMSE_CEILING_PCT:
        reasons.append("rmse_above_ceiling")
    if age_days is not None and age_days > STALE_AFTER_DAYS and rows:
        status = "stale"
    elif reasons:
        status = "uncalibrated"
    else:
        status = "calibrated"
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "as_of": day.isoformat(),
        "status": status,
        "reasons": reasons,
        "in_service_pipes": in_service,
        "observed_pipes": observed_pipes,
        "coverage_pct": coverage,
        "latest_observed_on": latest,
        "latest_age_days": age_days,
        **stats,
        "partial": status != "calibrated",
    }


def worst_pipes(store: Store, catchment_code: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Pipes ranked by calibration RMSE, worst first."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise invalid("limit", "must be a whole number between 1 and 100")
    catchment = specs.optional_code(catchment_code, "catchment")
    ranked = [
        {
            "pipe_code": pipe_code,
            "catchment_code": group[0]["catchment_code"],
            "material": group[0]["material"],
            **error_stats(group),
            "suggested_factor": suggested_factor(group),
            "latest_observed_on": max(str(row["observed_on"]) for row in group),
        }
        for pipe_code, group in _grouped(_scoped_rows(store, catchment), "pipe_code").items()
    ]
    ranked.sort(key=lambda entry: (-(entry["rmse_pct"] or 0.0), entry["pipe_code"]))
    return {
        "catchment_code": catchment,
        "pipes": ranked[:limit],
        "ranked_pipes": len(ranked),
        "partial": not ranked,
    }


def list_adjustments(store: Store, pipe_code: str | None = None) -> list[dict[str, Any]]:
    """Accepted roughness adjustments, newest effective date first."""
    pipe = specs.optional_code(pipe_code, "pipe")
    rows = store.query_all(
        "SELECT a.*, p.material, p.catchment_code FROM pipe_roughness_adjustments a"
        " JOIN pipe_segments p ON p.code = a.pipe_code"
        " WHERE (? IS NULL OR a.pipe_code = ?)"
        " ORDER BY a.effective_from DESC, a.code",
        (pipe, pipe),
    )
    adjusted = []
    for row in rows:
        base_n = hydraulics.ROUGHNESS_N[str(row["material"])]
        adjusted.append(
            {
                **row,
                "base_roughness_n": base_n,
                "effective_roughness_n": round(base_n * float(row["factor"]), 5),
            }
        )
    return adjusted


def network_overview(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Calibration status of every catchment, worst state first."""
    order = {"uncalibrated": 0, "stale": 1, "calibrated": 2}
    statuses = [
        catchment_status(store, str(catchment["code"]), as_of)
        for catchment in list_catchments(store, plant_code)
    ]
    statuses.sort(key=lambda entry: (order[str(entry["status"])], entry["catchment_code"]))
    counts = {state: sum(1 for entry in statuses if entry["status"] == state) for state in order}
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "catchments": statuses,
        **counts,
        "partial": not statuses or any(entry["partial"] for entry in statuses),
    }


def method_breakdown(store: Store, catchment_code: str | None = None) -> dict[str, Any]:
    """Calibration error split by observation method.

    If one survey method disagrees with the model while others
    agree, the method is suspect before the model is: a level
    logger in a silted chamber and a flow survey should not be
    pooled blindly.
    """
    catchment = specs.optional_code(catchment_code, "catchment")
    methods = []
    for method, group in sorted(_grouped(_scoped_rows(store, catchment), "method").items()):
        methods.append(
            {
                "method": method,
                **_pooled(group),
                "latest_observed_on": max(str(row["observed_on"]) for row in group),
            }
        )
    return _breakdown_result(catchment, "methods", methods)
