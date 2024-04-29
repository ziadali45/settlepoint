"""CLI handlers for energy and carbon commands.

Carbon, aeration, digester and CHP handlers live here,
mirroring ``cli_parser_energy``.
"""

from __future__ import annotations

import argparse

from settlepoint import aeration, carbon, chp, digester
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.store import Store


def _carbon_query(args: argparse.Namespace) -> carbon.CarbonQuery:
    return carbon.CarbonQuery(args.plant, args.since, args.until, args.electricity_factor)


def carbon_report(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.carbon_report(store, _carbon_query(args))
    return negative_if(result, result["partial"])


def carbon_trend(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.monthly_trend(store, _carbon_query(args))
    return negative_if(result, result["partial"])


ENERGY_HANDLERS: dict[str, Handler] = {
    "carbon_report": carbon_report,
    "carbon_trend": carbon_trend,
    "carbon_compare": call_negative(
        carbon.compare_plants, "partial", "since", "until", electricity_factor="electricity_factor"
    ),
    "aeration_check": call_negative(
        aeration.aeration_check,
        lambda r: r["partial"] or bool(r["recommendations"]),
        "plant",
        "since",
        "until",
        target_low_mg_l="target_low_mg_l",
        target_high_mg_l="target_high_mg_l",
        aeration_share_pct="aeration_share_pct",
    ),
    "digester_record": call_negative(
        digester.record_reading,
        lambda r: not r["stable"],
        "actor",
        "plant",
        "on_date",
        "feed_vs_kg",
        "gas_m3",
        "methane_pct",
        "temperature_c",
        volatile_acids_mg_l="volatile_acids_mg_l",
        alkalinity_mg_l="alkalinity_mg_l",
    ),
    "digester_readings": call(digester.list_readings, "plant", "since", "until"),
    "digester_summary": call_negative(
        digester.digester_summary,
        lambda r: r["partial"] or bool(r["unstable_days"]),
        "plant",
        "since",
        "until",
    ),
    "digester_trend": call_negative(digester.digester_trend, "partial", "plant"),
    "chp_record": call_negative(
        chp.record_run,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        "gas_m3",
        "methane_pct",
        "electricity_kwh",
        "run_hours",
        heat_kwh="heat_kwh",
        flare_m3="flare_m3",
    ),
    "chp_runs": call(chp.list_runs, "plant", "since", "until"),
    "chp_summary": call_negative(
        chp.chp_summary,
        lambda r: r["partial"] or bool(r["low_efficiency_days"] or r["high_flare_days"]),
        "plant",
        "since",
        "until",
    ),
    "chp_trend": call_negative(chp.chp_trend, "partial", "plant"),
    "chp_compare": call_negative(chp.compare_plants, "partial", "since", "until"),
}
