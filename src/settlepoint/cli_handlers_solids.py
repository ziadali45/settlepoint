"""CLI handlers for solids-handling commands.

Sludge age, thickening, grit and return-liquor handlers live
here, mirroring ``cli_parser_solids``.
"""

from __future__ import annotations

from settlepoint import sludge_age, thickening
from settlepoint.cli_support import Handler, call, call_negative

SOLIDS_HANDLERS: dict[str, Handler] = {
    "sludge_age_record": call_negative(
        sludge_age.record_reading,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        "basin_volume_m3",
        "mlss_mg_l",
        "waste_flow_m3d",
        "effluent_flow_m3d",
        mlvss_mg_l="mlvss_mg_l",
        waste_solids_mg_l="waste_solids_mg_l",
        effluent_tss_mg_l="effluent_tss_mg_l",
        influent_bod_kg="influent_bod_kg",
        ras_flow_m3d="ras_flow_m3d",
        ras_solids_mg_l="ras_solids_mg_l",
        svi_ml_g="svi_ml_g",
        temperature_c="temperature_c",
    ),
    "sludge_age_readings": call(sludge_age.list_readings, "plant", "since", "until"),
    "sludge_age_summary": call_negative(
        sludge_age.sludge_age_summary,
        lambda r: r["partial"] or bool(r["low_srt_days"] or r["bulking_days"]),
        "plant",
        "since",
        "until",
    ),
    "sludge_age_trend": call_negative(sludge_age.sludge_age_trend, "partial", "plant"),
    "sludge_age_wasting_plan": call_negative(
        sludge_age.wasting_plan, "partial", "plant", "target_srt_days"
    ),
    "sludge_age_compare": call_negative(sludge_age.compare_plants, "partial", "since", "until"),
    "thickener_add": call(
        thickening.create_thickener,
        "actor",
        "code",
        "plant",
        "name",
        kind="kind",
        surface_area_m2="surface_area_m2",
        max_solids_loading_kg_m2_d="max_solids_loading_kg_m2_d",
        target_thickened_pct="target_thickened_pct",
    ),
    "thickener_list": call(thickening.list_thickeners, "plant", "status"),
    "thickener_show": call(thickening.get_thickener, "code"),
    "thickener_status": call(thickening.set_status, "actor", "code", "status"),
    "thickener_record": call_negative(
        thickening.record_reading,
        lambda r: not r["performing"],
        "actor",
        "code",
        "on_date",
        "feed_flow_m3d",
        "feed_solids_pct",
        thickened_flow_m3d="thickened_flow_m3d",
        thickened_solids_pct="thickened_solids_pct",
        supernatant_tss_mg_l="supernatant_tss_mg_l",
        polymer_kg="polymer_kg",
        run_hours="run_hours",
    ),
    "thickener_readings": call(thickening.list_readings, "code", "since", "until"),
    "thickener_summary": call_negative(
        thickening.thickener_summary,
        lambda r: r["partial"] or bool(r["below_target_days"] or r["supernatant_days"]),
        "code",
        "since",
        "until",
    ),
    "thickener_trend": call_negative(thickening.thickener_trend, "partial", "code"),
}
