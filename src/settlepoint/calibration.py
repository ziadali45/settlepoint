"""Network hydraulic model calibration against field observations.

A hydraulic model is only as good as its last confrontation with
measured flow. Each observation pairs the flow (and optionally the
level) seen in one pipe segment with what the model predicted for
the same conditions, so bias and scatter are numbers rather than
opinions. Because Manning flow varies inversely with roughness,
the median modelled/observed ratio is the factor that would bring
the model's roughness onto the observations; accepting that factor
is a separate, audited decision, never a side effect of recording.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

from settlepoint import hydraulics, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.network_assets import get_pipe
from settlepoint.store import Store, require_actor

# An observation counts as fitting when modelled flow is within
# this share of observed flow.
TOLERANCE_PCT = 10.0
# A catchment model is trusted only while its newest observation
# is younger than this and its RMSE stays under the ceiling.
STALE_AFTER_DAYS = 365
RMSE_CEILING_PCT = 15.0
MIN_COVERAGE_PCT = 50.0
# Fewer observations than this cannot support a roughness change.
MIN_BASIS_OBSERVATIONS = 3
FACTOR_MIN = 0.5
FACTOR_MAX = 2.0

# Shared with calibration_report: observations joined to their pipe.
OBSERVATION_SELECT = (
    "SELECT o.*, p.catchment_code, p.material, p.diameter_mm"
    " FROM calibration_observations o"
    " JOIN pipe_segments p ON p.code = o.pipe_code"
)


def _error_pct(row: dict[str, Any]) -> float:
    observed = float(row["observed_flow_l_s"])
    return 100.0 * (float(row["modelled_flow_l_s"]) - observed) / observed


def _enrich(row: dict[str, Any]) -> dict[str, Any]:
    error = _error_pct(row)
    level_error = None
    if row["observed_level_m"] is not None and row["modelled_level_m"] is not None:
        level_error = round(float(row["modelled_level_m"]) - float(row["observed_level_m"]), 3)
    return {
        **row,
        "error_l_s": round(float(row["modelled_flow_l_s"]) - float(row["observed_flow_l_s"]), 3),
        "error_pct": round(error, 2),
        "level_error_m": level_error,
        "within_tolerance": abs(error) <= TOLERANCE_PCT,
    }


def error_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Bias, scatter and tolerance hit-rate over observation rows."""
    if not rows:
        return {
            "observations": 0,
            "bias_pct": None,
            "mae_pct": None,
            "rmse_pct": None,
            "max_abs_error_pct": None,
            "within_tolerance_pct": None,
            "level_bias_m": None,
            "level_rmse_m": None,
        }
    errors = [_error_pct(row) for row in rows]
    level_errors = [
        float(row["modelled_level_m"]) - float(row["observed_level_m"])
        for row in rows
        if row["observed_level_m"] is not None and row["modelled_level_m"] is not None
    ]
    return {
        "observations": len(rows),
        "bias_pct": round(statistics.fmean(errors), 2),
        "mae_pct": round(statistics.fmean(abs(error) for error in errors), 2),
        "rmse_pct": round(math.sqrt(statistics.fmean(error * error for error in errors)), 2),
        "max_abs_error_pct": round(max(abs(error) for error in errors), 2),
        "within_tolerance_pct": ranking.pct(
            sum(1 for error in errors if abs(error) <= TOLERANCE_PCT), len(errors)
        ),
        "level_bias_m": round(statistics.fmean(level_errors), 3) if level_errors else None,
        "level_rmse_m": round(
            math.sqrt(statistics.fmean(error * error for error in level_errors)), 3
        )
        if level_errors
        else None,
    }


def record_observation(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    observed_on: str,
    method: str,
    observed_flow_l_s: float,
    modelled_flow_l_s: float,
    *,
    observed_level_m: float | None = None,
    modelled_level_m: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Record one modelled-versus-observed pair for a pipe segment."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(observed_on, "observed_on").isoformat()
    method = specs.require_choice(method, specs.CALIBRATION_METHODS, "method")
    observed = specs.require_positive(observed_flow_l_s, "observed_flow_l_s")
    modelled = specs.require_positive(modelled_flow_l_s, "modelled_flow_l_s")
    if not 0.1 <= modelled / observed <= 10.0:
        raise invalid(
            "modelled_flow_l_s", "differs from observed flow by more than a factor of ten"
        )
    if (observed_level_m is None) != (modelled_level_m is None):
        raise invalid("observed_level_m", "levels must be recorded as a modelled/observed pair")
    levels = specs.optional_non_negative(
        {"observed_level_m": observed_level_m, "modelled_level_m": modelled_level_m}
    )
    with store.transaction():
        pipe = get_pipe(store, pipe_code)
        if pipe["status"] in ("abandoned", "collapsed"):
            raise conflict(f"pipe {pipe['code']} is {pipe['status']} and cannot be calibrated")
        if store.exists("calibration_observations", code):
            raise duplicate("calibration observation", code)
        store.execute(
            "INSERT INTO calibration_observations (code, pipe_code, observed_on, method,"
            " observed_flow_l_s, modelled_flow_l_s, observed_level_m, modelled_level_m,"
            " note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                pipe["code"],
                day,
                method,
                observed,
                modelled,
                levels["observed_level_m"],
                levels["modelled_level_m"],
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "calibration_observation", code, str(pipe["code"]))
    return _enrich(store.fetch_code("calibration_observations", "calibration observation", code))


def list_observations(
    store: Store,
    pipe_code: str | None = None,
    catchment_code: str | None = None,
    method: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    """Observations newest first, optionally scoped to pipe or catchment."""
    pipe = specs.optional_code(pipe_code, "pipe")
    catchment = specs.optional_code(catchment_code, "catchment")
    chosen = specs.optional_choice(method, specs.CALIBRATION_METHODS, "method")
    rows = store.query_all(
        OBSERVATION_SELECT
        + " WHERE (? IS NULL OR o.pipe_code = ?) AND (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR o.method = ?)"
        " AND (? IS NULL OR o.observed_on >= ?) AND (? IS NULL OR o.observed_on <= ?)"
        " ORDER BY o.observed_on DESC, o.code",
        (
            pipe,
            pipe,
            catchment,
            catchment,
            chosen,
            chosen,
            *specs.optional_date_range(since, until),
        ),
    )
    return [_enrich(row) for row in rows]


def _pipe_rows(store: Store, pipe_code: str) -> list[dict[str, Any]]:
    return store.query_all(
        OBSERVATION_SELECT + " WHERE o.pipe_code = ? ORDER BY o.observed_on, o.code", (pipe_code,)
    )


def suggested_factor(rows: list[dict[str, Any]]) -> float | None:
    """Median modelled/observed ratio: the roughness multiplier.

    Manning flow is proportional to 1/n, so scaling roughness by
    modelled/observed scales modelled flow onto observed flow.
    The median keeps one bad survey day from steering the model.
    """
    if not rows:
        return None
    ratios = [float(row["modelled_flow_l_s"]) / float(row["observed_flow_l_s"]) for row in rows]
    return round(statistics.median(ratios), 4)


def pipe_calibration(store: Store, pipe_code: str) -> dict[str, Any]:
    """Error statistics and roughness verdict for one pipe segment."""
    pipe = get_pipe(store, pipe_code)
    rows = _pipe_rows(store, str(pipe["code"]))
    stats = error_stats(rows)
    factor = suggested_factor(rows)
    base_n = hydraulics.ROUGHNESS_N[str(pipe["material"])]
    if len(rows) < MIN_BASIS_OBSERVATIONS:
        recommendation = "insufficient_data"
    elif factor is not None and not FACTOR_MIN <= factor <= FACTOR_MAX:
        recommendation = "investigate_before_adjusting"
    elif (
        abs(float(stats["bias_pct"])) <= TOLERANCE_PCT
        and float(stats["rmse_pct"]) <= RMSE_CEILING_PCT
    ):
        recommendation = "keep_roughness"
    else:
        recommendation = "adjust_roughness"
    accepted = store.query_one(
        "SELECT * FROM pipe_roughness_adjustments WHERE pipe_code = ?"
        " ORDER BY effective_from DESC, code DESC LIMIT 1",
        (pipe["code"],),
    )
    return {
        "pipe_code": pipe["code"],
        "catchment_code": pipe["catchment_code"],
        "material": pipe["material"],
        "diameter_mm": pipe["diameter_mm"],
        **stats,
        "latest_observed_on": rows[-1]["observed_on"] if rows else None,
        "base_roughness_n": base_n,
        "suggested_factor": factor,
        "suggested_roughness_n": round(base_n * factor, 5) if factor is not None else None,
        "accepted_factor": float(accepted["factor"]) if accepted else None,
        "accepted_from": accepted["effective_from"] if accepted else None,
        "effective_roughness_n": round(base_n * float(accepted["factor"]), 5)
        if accepted
        else base_n,
        "recommendation": recommendation,
        "partial": len(rows) < MIN_BASIS_OBSERVATIONS,
    }


def accept_adjustment(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    effective_from: str,
    factor: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Accept a roughness factor for a pipe, from a stated date.

    Without an explicit factor the suggested median ratio is
    accepted. Either way the basis observation count is frozen on
    the row, so a later reader can see how much evidence the
    decision rested on; fewer than three observations is refused.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    chosen = specs.require_positive(factor, "factor") if factor is not None else None
    if chosen is not None and not FACTOR_MIN <= chosen <= FACTOR_MAX:
        raise invalid("factor", f"must be between {FACTOR_MIN} and {FACTOR_MAX}")
    with store.transaction():
        pipe = get_pipe(store, pipe_code)
        if pipe["status"] in ("abandoned", "collapsed"):
            raise conflict(f"pipe {pipe['code']} is {pipe['status']} and cannot be adjusted")
        rows = _pipe_rows(store, str(pipe["code"]))
        if len(rows) < MIN_BASIS_OBSERVATIONS:
            raise conflict(
                f"pipe {pipe['code']} has {len(rows)} observations;"
                f" {MIN_BASIS_OBSERVATIONS} are required before adjusting roughness"
            )
        applied = chosen if chosen is not None else suggested_factor(rows)
        if applied is None or not FACTOR_MIN <= applied <= FACTOR_MAX:
            raise conflict(
                "suggested factor is outside the acceptable range; investigate the pipe first"
            )
        if store.exists("pipe_roughness_adjustments", code):
            raise duplicate("roughness adjustment", code)
        store.execute(
            "INSERT INTO pipe_roughness_adjustments (code, pipe_code, effective_from,"
            " factor, basis_observations, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                pipe["code"],
                day,
                applied,
                len(rows),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "adjust", "pipe_segment", str(pipe["code"]), f"factor={applied}")
    base_n = hydraulics.ROUGHNESS_N[str(pipe["material"])]
    row = store.fetch_code("pipe_roughness_adjustments", "roughness adjustment", code)
    return {
        **row,
        "material": pipe["material"],
        "base_roughness_n": base_n,
        "effective_roughness_n": round(base_n * applied, 5),
    }
