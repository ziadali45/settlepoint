"""Odour weather scenarios and dispersion screening runs.

The pure plume model and emission sources stay in
``odour_dispersion``; receptors stay in ``odour_receptors``.
A run snapshots threshold and frequency so later edits cannot
rewrite it.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import not_found
from settlepoint.store import Store

Row = dict[str, Any]

_RUN_SELECT = (
    "SELECT r.*, s.name AS source_name, s.source_kind, s.emission_rate_ou_s,"
    " rec.name AS receptor_name, rec.receptor_kind, rec.distance_m, rec.bearing_deg,"
    " sc.name AS scenario_name, sc.wind_speed_m_s, sc.wind_from_deg, sc.stability_class"
    " FROM odour_dispersion_runs r"
    " JOIN odour_sources s ON s.code = r.source_code"
    " JOIN odour_receptors rec ON rec.code = r.receptor_code"
    " JOIN odour_scenarios sc ON sc.code = r.scenario_code"
)


def _run_payload(row: Row) -> Row:
    return {
        **row,
        "exceeds_threshold": bool(row["exceeds_threshold"]),
        "headroom_ou_m3": round(float(row["threshold_ou_m3"]) - float(row["predicted_ou_m3"]), 4),
    }


def get_run(store: Store, code: str) -> Row:
    row = store.query_one(_RUN_SELECT + " WHERE r.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("odour dispersion run", specs.require_code(code))
    return _run_payload(row)


def list_runs(
    store: Store,
    plant_code: str | None = None,
    source_code: str | None = None,
    receptor_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    source = specs.optional_code(source_code, "source")
    receptor = specs.optional_code(receptor_code, "receptor")
    window = specs.optional_date_range(since, until)
    rows = store.query_all(
        _RUN_SELECT + " WHERE (? IS NULL OR r.plant_code = ?)"
        " AND (? IS NULL OR r.source_code = ?) AND (? IS NULL OR r.receptor_code = ?)"
        " AND (? IS NULL OR r.run_on >= ?) AND (? IS NULL OR r.run_on <= ?)"
        " ORDER BY r.run_on DESC, r.code",
        (plant, plant, source, source, receptor, receptor, *window),
    )
    return [_run_payload(row) for row in rows]
