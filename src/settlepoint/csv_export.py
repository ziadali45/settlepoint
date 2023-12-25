"""CSV exports of operational datasets for spreadsheets and regulators.

Each dataset is a fixed, literal query with bound filter parameters;
the dataset name selects from a closed registry, never from caller
SQL. Files are written ``0600`` like other exports, with a header row
and ISO dates, so they open cleanly in any spreadsheet.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store

# dataset -> (columns, query with plant/since/until nullable parameters)
_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "flow": (
        ("plant_code", "reading_date", "flow_m3", "rainfall_mm"),
        "SELECT plant_code, reading_date, flow_m3, rainfall_mm FROM flow_readings"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR reading_date >= ?) AND (? IS NULL OR reading_date <= ?)"
        " ORDER BY plant_code, reading_date",
    ),
    "lab_results": (
        ("plant_code", "sample_code", "point", "sampled_at", "parameter", "value", "unit"),
        "SELECT s.plant_code, s.code AS sample_code, s.point, s.sampled_at,"
        " r.parameter, r.value, r.unit"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " AND (? IS NULL OR date(s.sampled_at) >= ?) AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY s.sampled_at, s.code, r.parameter",
    ),
    "sludge": (
        (
            "plant_code",
            "code",
            "produced_on",
            "wet_tonnes",
            "dry_solids_pct",
            "dry_tonnes",
            "status",
            "disposal_route",
            "disposed_on",
            "cost_cents",
        ),
        "SELECT plant_code, code, produced_on, wet_tonnes, dry_solids_pct,"
        " ROUND(wet_tonnes * dry_solids_pct / 100.0, 3) AS dry_tonnes,"
        " status, disposal_route, disposed_on, cost_cents FROM sludge_batches"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR produced_on >= ?) AND (? IS NULL OR produced_on <= ?)"
        " ORDER BY produced_on, code",
    ),
    "energy": (
        ("plant_code", "meter_code", "kind", "reading_date", "consumption", "unit", "cost_cents"),
        "SELECT m.plant_code, m.code AS meter_code, m.kind, r.reading_date,"
        " r.consumption, m.unit, r.cost_cents"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR r.reading_date >= ?) AND (? IS NULL OR r.reading_date <= ?)"
        " ORDER BY r.reading_date, m.code",
    ),
    "overflows": (
        (
            "plant_code",
            "catchment_code",
            "code",
            "started_at",
            "ended_at",
            "estimated_volume_m3",
            "cause",
            "status",
        ),
        "SELECT c.plant_code, o.catchment_code, o.code, o.started_at, o.ended_at,"
        " o.estimated_volume_m3, o.cause, o.status"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR date(o.started_at) >= ?) AND (? IS NULL OR date(o.started_at) <= ?)"
        " ORDER BY o.started_at, o.code",
    ),
    "nutrients": (
        (
            "plant_code",
            "read_on",
            "flow_m3d",
            "influent_tn_mg_l",
            "effluent_tn_mg_l",
            "influent_tp_mg_l",
            "effluent_tp_mg_l",
            "effluent_ammonia_mg_l",
        ),
        "SELECT plant_code, read_on, flow_m3d, influent_tn_mg_l, effluent_tn_mg_l,"
        " influent_tp_mg_l, effluent_tp_mg_l, effluent_ammonia_mg_l"
        " FROM nutrient_readings"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY plant_code, read_on",
    ),
}

DATASETS = tuple(sorted(_DATASETS))


def export_csv(
    store: Store,
    dataset: str,
    path: str | Path,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    if dataset not in _DATASETS:
        raise invalid("dataset", f"must be one of {', '.join(DATASETS)}")
    columns, query = _DATASETS[dataset]
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(query, (plant, plant, *specs.optional_date_range(since, until)))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: "" if row[column] is None else row[column] for column in columns})
    target = Path(path)
    target.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    target.chmod(0o600)
    return {"dataset": dataset, "path": str(target), "rows": len(rows), "columns": list(columns)}
