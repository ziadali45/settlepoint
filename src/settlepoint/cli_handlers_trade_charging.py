"""Handlers for trade-effluent charging depth commands."""

from __future__ import annotations

from settlepoint import (
    trade_adjustments,
    trade_charging,
    trade_charging_arrears,
    trade_charging_reports,
    trade_charging_strength,
    trade_reconciliations,
)
from settlepoint.cli_support import Handler, call, call_negative, money
from settlepoint.trade_charging_forecast import forecast_charge, tariff_what_if

TRADE_CHARGING_HANDLERS: dict[str, Handler] = {
    "trade_charging_campaign_add": call(
        trade_charging.create_campaign,
        "actor",
        "code",
        "consent",
        campaign_period_start="period_start",
        campaign_period_end="period_end",
        campaign_planned_samples="planned_samples",
        campaign_sample_kind="sample_kind",
    ),
    "trade_charging_campaign_list": call(trade_charging.list_campaigns, "consent", "status"),
    "trade_charging_campaign_show": call(trade_charging.get_campaign, "code"),
    "trade_charging_campaign_status": call_negative(
        trade_charging.set_campaign_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
    ),
    "trade_charging_sample_add": call(
        trade_charging.record_sample,
        "actor",
        "code",
        "campaign",
        sample_sampled_on="sampled_on",
        sample_aliquots="aliquots",
        sample_composite_hours="composite_hours",
        sample_bod_mg_l="bod_mg_l",
        sample_ss_mg_l="ss_mg_l",
    ),
    "trade_charging_sample_list": call(trade_charging.list_samples, "campaign", "status"),
    "trade_charging_sample_status": call_negative(
        trade_charging.set_sample_status,
        lambda r: r["status"] == "rejected",
        "actor",
        "code",
        "status",
    ),
    "trade_charging_campaign_progress": call_negative(
        trade_charging.campaign_progress, "partial", "code"
    ),
    "trade_charging_strength_profile": call_negative(
        trade_charging_strength.strength_profile, "partial", "consent", "period_start", "period_end"
    ),
    "trade_charging_adjustment_add": call(
        trade_adjustments.create_adjustment,
        "actor",
        "code",
        "charge",
        adjustment_kind="kind",
        adjustment_reason_code="reason_code",
        adjustment_amount_cents=("amount", money("amount")),
    ),
    "trade_charging_adjustment_list": call(
        trade_adjustments.list_adjustments, "charge", "status", adjustment_kind="kind"
    ),
    "trade_charging_adjustment_show": call(trade_adjustments.get_adjustment, "code"),
    "trade_charging_adjustment_transition": call_negative(
        trade_adjustments.transition_adjustment,
        lambda r: r["status"] in ("rejected", "void"),
        "actor",
        "code",
        "status",
        adjustment_applied_on="applied_on",
    ),
    "trade_charging_effective_total": call_negative(
        trade_adjustments.effective_charge, "partial", "code"
    ),
    "trade_charging_reconciliation_add": call_negative(
        trade_reconciliations.create_reconciliation,
        lambda r: r["partial"] or int(r["variance_cents"]) != 0,
        "actor",
        "code",
        "charge",
    ),
    "trade_charging_reconciliation_list": call(
        trade_reconciliations.list_reconciliations, "consent", "status"
    ),
    "trade_charging_reconciliation_show": call_negative(
        trade_reconciliations.get_reconciliation,
        lambda r: r["partial"] or r["status"] == "disputed",
        "code",
    ),
    "trade_charging_reconciliation_transition": call_negative(
        trade_reconciliations.transition_reconciliation,
        lambda r: r["status"] == "disputed",
        "actor",
        "code",
        "status",
    ),
    "trade_charging_forecast": call_negative(
        forecast_charge,
        "partial",
        "consent",
        forecast_days="forecast_days",
        basis_days="basis_days",
        forecast_as_of="as_of",
    ),
    "trade_charging_tariff_what_if": call_negative(
        tariff_what_if,
        "partial",
        "consent",
        "period_start",
        "period_end",
        alt_fixed_cents=("alt_fixed", money("alt_fixed")),
        alt_reception_cents_per_m3=("alt_reception", money("alt_reception")),
        alt_volume_cents_per_m3=("alt_volume", money("alt_volume")),
        alt_bod_cents_per_kg=("alt_bod", money("alt_bod")),
        alt_ss_cents_per_kg=("alt_ss", money("alt_ss")),
        alt_exceedance_surcharge_pct="alt_surcharge_pct",
    ),
    "trade_charging_tariff_compare": call_negative(
        trade_charging_reports.tariff_compare, "partial", "period_start", "period_end"
    ),
    "trade_charging_arrears": call_negative(
        trade_charging_arrears.arrears_ageing, "partial", "customer", arrears_as_of="as_of"
    ),
    "trade_charging_trend": call_negative(
        trade_charging_reports.charging_trend, "partial", "consent"
    ),
    "trade_charging_compare": call_negative(
        trade_charging_reports.charging_compare,
        "partial",
        "period_start",
        "period_end",
        compare_by="by",
    ),
    "trade_charging_watchlist": call_negative(
        trade_charging_reports.charging_watchlist,
        "partial",
        "plant",
        watchlist_as_of="as_of",
        stale_days="stale_days",
    ),
}

TRADE_CHARGING_HANDLERS.update(
    {
        "trade_charging_statement": call_negative(
            trade_charging_arrears.customer_statement,
            lambda r: r["partial"] or int(r["outstanding_cents"]) > 0,
            "customer",
        ),
        "trade_charging_summary": call_negative(
            trade_charging_strength.charging_summary,
            "partial",
            "plant",
            "period_start",
            "period_end",
        ),
    }
)
