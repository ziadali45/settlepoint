"""CLI handlers for liquid treatment-train commands.

Membrane, clarifier, tertiary filter and primary settlement
handlers live here, mirroring ``cli_parser_treatment``.
"""

from __future__ import annotations

from settlepoint import clarifier, membrane
from settlepoint.cli_support import Handler, call, call_negative

TREATMENT_HANDLERS: dict[str, Handler] = {
    "membrane_add": call(
        membrane.create_train,
        "actor",
        "code",
        "plant",
        "name",
        "membrane_area_m2",
        "design_flux_lmh",
        "max_tmp_kpa",
    ),
    "membrane_list": call(membrane.list_trains, "plant", "status"),
    "membrane_show": call(membrane.get_train, "code"),
    "membrane_status": call(membrane.set_status, "actor", "code", "status"),
    "membrane_record": call_negative(
        membrane.record_reading,
        lambda r: not r["performing"],
        "actor",
        "code",
        "on_date",
        "permeate_m3",
        "feed_m3",
        "tmp_kpa",
        temperature_c="temperature_c",
        run_hours="run_hours",
        turbidity_ntu="turbidity_ntu",
    ),
    "membrane_readings": call(membrane.list_readings, "code", "since", "until"),
    "membrane_clean": call(
        membrane.record_clean,
        "actor",
        "code",
        "train",
        "cleaned_on",
        "clean_kind",
        chemical="chemical",
        permeability_before="permeability_before",
        permeability_after="permeability_after",
        downtime_hours="downtime_hours",
    ),
    "membrane_cleans": call(membrane.list_cleans, "train"),
    "membrane_summary": call_negative(
        membrane.train_summary,
        lambda r: r["partial"] or bool(r["tmp_breach_days"] or r["turbidity_days"]),
        "code",
        "since",
        "until",
    ),
    "membrane_fouling": call_negative(
        membrane.fouling_forecast,
        lambda r: r["partial"] or r.get("already_below_threshold", False),
        "code",
        "clean_threshold",
    ),
    "membrane_compare": call_negative(membrane.compare_trains, "partial", "plant"),
    "membrane_capacity": call_negative(
        membrane.capacity_check,
        lambda r: not r["covers_requirement"] or r["partial"],
        "plant",
        "required_m3d",
    ),
    "clarifier_add": call(
        clarifier.create_clarifier,
        "actor",
        "code",
        "plant",
        "name",
        "surface_area_m2",
        depth_m="depth_m",
        max_sor_m_h="max_sor_m_h",
        max_solids_loading_kg_m2_h="max_solids_loading_kg_m2_h",
    ),
    "clarifier_list": call(clarifier.list_clarifiers, "plant", "status"),
    "clarifier_show": call(clarifier.get_clarifier, "code"),
    "clarifier_status": call(clarifier.set_status, "actor", "code", "status"),
    "clarifier_record": call_negative(
        clarifier.record_reading,
        lambda r: not r["performing"],
        "actor",
        "code",
        "on_date",
        "flow_m3d",
        "mlss_mg_l",
        ras_flow_m3d="ras_flow_m3d",
        blanket_depth_m="blanket_depth_m",
        effluent_tss_mg_l="effluent_tss_mg_l",
        scraper_run_hours="scraper_run_hours",
    ),
    "clarifier_readings": call(clarifier.list_readings, "code", "since", "until"),
    "clarifier_summary": call_negative(
        clarifier.clarifier_summary,
        lambda r: r["partial"] or bool(r["sor_breach_days"] or r["blanket_days"]),
        "code",
        "since",
        "until",
    ),
    "clarifier_capacity": call_negative(
        clarifier.capacity_check,
        lambda r: not r["covers_peak"] or r["partial"],
        "plant",
        "peak_flow_m3d",
    ),
}
