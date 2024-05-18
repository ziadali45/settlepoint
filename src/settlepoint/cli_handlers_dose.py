"""Handlers for dosing optimisation and permit forecast commands."""

from __future__ import annotations

from settlepoint import dose_opt, dose_reports, permit_forecast, permit_watchlist
from settlepoint.cli_support import Handler, call, call_negative

DOSE_HANDLERS: dict[str, Handler] = {
    "dose_opt_trial_add": call_negative(
        dose_opt.record_trial,
        lambda r: bool(r["problems"]),
        "actor",
        "code",
        "plant",
        "chemical",
        "parameter",
        "on_date",
        "dose_mg_l",
        "flow_m3d",
        "influent_mg_l",
        "effluent_mg_l",
        temperature_c="temperature_c",
        note="note",
    ),
    "dose_opt_trials": call(
        dose_opt.list_trials, "plant", "chemical", "parameter", "since", "until"
    ),
    "dose_opt_fit": call_negative(
        dose_opt.fit_response, "partial", "plant", "chemical", "parameter", "since", "until"
    ),
    "dose_opt_recommend": call_negative(
        dose_reports.recommend_dose,
        lambda r: r["partial"] or bool({"over_dosing", "under_dosing"} & set(r["flags"])),
        "plant",
        "chemical",
        "parameter",
        "influent_mg_l",
        "target_mg_l",
        "flow_m3d",
        current_dose_mg_l="current_dose_mg_l",
        temperature_c="temperature_c",
    ),
    "dose_opt_summary": call_negative(
        dose_reports.dose_summary,
        lambda r: r["partial"] or bool(r["problem_trials"]),
        "plant",
        "chemical",
        "parameter",
        "since",
        "until",
    ),
    "dose_opt_trend": call_negative(
        dose_reports.dose_trend, "partial", "plant", "chemical", "parameter"
    ),
    "dose_opt_compare": call_negative(
        dose_reports.compare_dose_plants, "partial", "chemical", "parameter", "since", "until"
    ),
    "permit_forecast_forecast": call_negative(
        permit_forecast.forecast_permit,
        lambda r: r["partial"] or r["risk_band"] in {"breached", "high"},
        "code",
        "parameter",
        "averaging",
        "lookback_days",
        "horizon_days",
        "as_of",
    ),
    "permit_forecast_watchlist": call_negative(
        permit_watchlist.permit_watchlist,
        lambda r: r["partial"] or bool(r["risk_counts"]["breached"] or r["risk_counts"]["high"]),
        "plant",
        "lookback_days",
        "horizon_days",
        "as_of",
    ),
    "permit_forecast_scenario": call_negative(
        permit_forecast.forecast_scenario,
        lambda r: r["partial"] or r["scenario"]["risk_band"] in {"breached", "high"},
        "code",
        "parameter",
        "load_reduction_pct",
        "averaging",
        "lookback_days",
        "horizon_days",
        "as_of",
    ),
    "permit_forecast_snapshot_add": call(
        permit_watchlist.add_snapshot,
        "actor",
        "code",
        "permit",
        "parameter",
        "averaging",
        "lookback_days",
        "horizon_days",
        "as_of",
        "load_reduction_pct",
        "note",
    ),
    "permit_forecast_snapshots": call(permit_watchlist.list_snapshots, "permit", "parameter"),
}
