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

from settlepoint import ranking, specs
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


def _stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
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
