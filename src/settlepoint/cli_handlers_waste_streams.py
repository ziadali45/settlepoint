"""CLI handlers for waste-stream commands.

Landbank spreading, screenings loads and septage reception
handlers live here, split from the plant-resources handlers.
"""

from __future__ import annotations

from settlepoint import landbank, screenings, septage
from settlepoint.cli_support import Handler, call, call_negative

WASTE_STREAM_HANDLERS: dict[str, Handler] = {
    "landbank_field_add": call(
        landbank.create_field,
        "actor",
        "code",
        "name",
        "area_ha",
        nitrogen_limit_kg_ha="nitrogen_limit_kg_ha",
        phosphorus_limit_kg_ha="phosphorus_limit_kg_ha",
    ),
    "landbank_fields": call(landbank.list_fields, "status"),
    "landbank_field_status": call(landbank.set_field_status, "actor", "code", "status"),
    "landbank_apply": call(
        landbank.apply_to_field,
        "actor",
        "code",
        "field",
        "batch",
        "on_date",
        dry_tonnes="dry_tonnes",
        nitrogen_pct="nitrogen_pct",
        phosphorus_pct="phosphorus_pct",
    ),
    "landbank_applications": call(landbank.list_applications, "field"),
    "landbank_summary": call_negative(
        landbank.landbank_summary, lambda r: r["partial"] or bool(r["near_ceiling_fields"]), "as_of"
    ),
    "screenings_record": call(
        screenings.record_load,
        "actor",
        "code",
        "plant",
        "kind",
        "on_date",
        "wet_tonnes",
        washed="washed",
        destination="destination",
        cost="cost",
    ),
    "screenings_list": call(screenings.list_loads, "plant", "kind", "since", "until"),
    "screenings_summary": call_negative(
        screenings.screenings_summary, "partial", "plant", "since", "until"
    ),
    "screenings_trend": call_negative(screenings.screenings_trend, "partial", "plant"),
    "septage_receive": call(
        septage.record_load,
        "actor",
        "code",
        "plant",
        "haulier",
        "source",
        "on_date",
        "volume_m3",
        bod_mg_l="bod_mg_l",
        charge="charge",
    ),
    "septage_list": call(septage.list_loads, "plant", "haulier", "since", "until"),
    "septage_summary": call_negative(septage.septage_summary, "partial", "plant", "since", "until"),
}
