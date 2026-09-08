"""CLI handlers for hydraulic calibration and RDII commands.

Thin like every handler module: unpack, call one domain function,
decide the exit code. A model that does not fit its observations,
a catchment that is not calibrated, and a catchment whose R-value
flags rehabilitation are negative answers (exit 1), not errors.
"""

from __future__ import annotations

from settlepoint import calibration, calibration_report, rdii, rdii_events, rdii_report
from settlepoint.cli_support import Handler, call, call_negative

HYDRO_HANDLERS: dict[str, Handler] = {
    "calibration_record": call_negative(
        calibration.record_observation,
        lambda r: not r["within_tolerance"],
        "actor",
        "code",
        "pipe",
        "on_date",
        "method",
        "observed_flow_l_s",
        "modelled_flow_l_s",
        observed_level_m="observed_level_m",
        modelled_level_m="modelled_level_m",
        note="note",
    ),
    "calibration_list": call(
        calibration.list_observations, "pipe", "catchment", "method", "since", "until"
    ),
    "calibration_pipe": call_negative(
        calibration.pipe_calibration,
        lambda r: r["partial"] or r["recommendation"] != "keep_roughness",
        "code",
    ),
    "calibration_cohorts": call_negative(
        calibration_report.material_cohorts, "partial", "catchment"
    ),
    "calibration_catchment": call_negative(
        calibration_report.catchment_status, "partial", "code", "as_of"
    ),
    "calibration_worst": call_negative(
        calibration_report.worst_pipes,
        lambda r: (
            r["partial"]
            or any((pipe["rmse_pct"] or 0) > calibration.RMSE_CEILING_PCT for pipe in r["pipes"])
        ),
        "catchment",
        "limit",
    ),
    "calibration_overview": call_negative(
        calibration_report.network_overview, "partial", "plant", "as_of"
    ),
    "calibration_adjust": call(
        calibration.accept_adjustment,
        "actor",
        "code",
        "pipe",
        "effective_from",
        factor="factor",
        note="note",
    ),
    "calibration_adjustments": call(calibration_report.list_adjustments, "pipe"),
    "calibration_methods": call_negative(
        calibration_report.method_breakdown, "partial", "catchment"
    ),
    "rdii_record": call(
        rdii.record_day,
        "actor",
        "catchment",
        "on_date",
        "flow_m3",
        "rainfall_mm",
        peak_flow_m3d="peak_flow_m3d",
    ),
    "rdii_list": call(rdii.list_days, "catchment", "since", "until"),
    "rdii_baseline": call_negative(rdii.baseline_report, "partial", "catchment", "since", "until"),
    "rdii_events": call_negative(
        rdii_events.storm_events, "partial", "catchment", "since", "until", "min_rain_mm"
    ),
    "rdii_summary": call_negative(
        rdii_events.catchment_summary,
        lambda r: r["partial"] or r["rehabilitation_flag"],
        "catchment",
        "since",
        "until",
        "min_rain_mm",
    ),
    "rdii_seasonal": call_negative(
        rdii_report.seasonal_summary, "partial", "catchment", "since", "until"
    ),
    "rdii_rank": call_negative(
        rdii_report.rank_catchments,
        lambda r: r["partial"] or bool(r["rehabilitation_candidates"]),
        "plant",
        "since",
        "until",
        "min_rain_mm",
    ),
    "rdii_response": call_negative(
        rdii_report.response_curve, "partial", "catchment", "since", "until"
    ),
}
