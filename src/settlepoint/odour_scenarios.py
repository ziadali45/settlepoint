"""Odour weather scenarios and dispersion screening runs.

The pure plume model and emission sources stay in
``odour_dispersion``; receptors stay in ``odour_receptors``.
A run snapshots threshold and frequency so later edits cannot
rewrite it.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.odour_dispersion import (
    alignment_factor,
    get_scenario,
    get_source,
    odour_hours_pct,
    predict,
)
from settlepoint.odour_receptors import get_receptor
from settlepoint.store import Store, require_actor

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


def run_dispersion(
    store: Store,
    actor: str | None,
    code: str,
    source_code: str,
    receptor_code: str,
    scenario_code: str,
    run_on: str,
) -> Row:
    """Run the screening plume for one source/receptor/scenario.

    All three must share one plant and be unretired; threshold and
    frequency are snapshotted so later edits cannot rewrite it.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(run_on, "run_on")
    with store.transaction():
        source = get_source(store, source_code)
        receptor = get_receptor(store, receptor_code)
        scenario = get_scenario(store, scenario_code)
        plants = {source["plant_code"], receptor["plant_code"], scenario["plant_code"]}
        if len(plants) != 1:
            raise invalid("receptor", "source, receptor and scenario must share one plant")
        for label, entity in (("source", source), ("receptor", receptor), ("scenario", scenario)):
            if entity["status"] == "retired":
                raise conflict(f"a retired {label} cannot be modelled")
        if store.exists("odour_dispersion_runs", code):
            raise duplicate("odour dispersion run", code)
        alignment = alignment_factor(
            float(scenario["wind_from_deg"]), float(receptor["bearing_deg"])
        )
        predicted, sigma_y, sigma_z = predict(
            float(source["emission_rate_ou_s"]),
            float(scenario["wind_speed_m_s"]),
            float(receptor["distance_m"]),
            float(source["stack_height_m"]),
            str(scenario["stability_class"]),
            alignment,
        )
        h2s_mg_m3, _, _ = predict(
            float(source["h2s_mg_s"]),
            float(scenario["wind_speed_m_s"]),
            float(receptor["distance_m"]),
            float(source["stack_height_m"]),
            str(scenario["stability_class"]),
            alignment,
        )
        threshold, frequency = float(receptor["threshold_ou_m3"]), float(scenario["frequency_pct"])
        store.insert_row(
            "odour_dispersion_runs",
            {
                "code": code,
                "plant_code": source["plant_code"],
                "source_code": source["code"],
                "receptor_code": receptor["code"],
                "scenario_code": scenario["code"],
                "run_on": day.isoformat(),
                "sigma_y_m": round(sigma_y, 4),
                "sigma_z_m": round(sigma_z, 4),
                "alignment": alignment,
                "predicted_ou_m3": round(predicted, 4),
                "predicted_h2s_ug_m3": round(h2s_mg_m3 * 1000.0, 4),
                "threshold_ou_m3": threshold,
                "frequency_pct": frequency,
                "odour_hours_pct": odour_hours_pct(predicted, threshold, frequency),
                "exceeds_threshold": 1 if predicted > threshold else 0,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "run", "odour_dispersion_run", code, str(source["code"]))
    row = store.query_one_required(_RUN_SELECT + " WHERE r.code = ?", (code,))
    return _run_payload(row)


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
