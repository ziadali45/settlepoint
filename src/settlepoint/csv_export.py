"""CSV exports of operational datasets for spreadsheets and regulators.

Each dataset is a fixed, literal query with bound filter parameters,
defined in the ``csv_datasets_*`` module for its area; the dataset
name selects from this closed registry, never from caller SQL.
Files are written ``0600`` like other exports, with a header row
and ISO dates, so they open cleanly in any spreadsheet.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from settlepoint import specs
from settlepoint.csv_datasets_carbon_accounting import CARBON_ACCOUNTING_DATASETS
from settlepoint.csv_datasets_hydro_cal import HYDRO_CAL_DATASETS
from settlepoint.csv_datasets_network import NETWORK_DATASETS
from settlepoint.csv_datasets_operations import OPERATIONS_DATASETS
from settlepoint.csv_datasets_outfall import OUTFALL_DATASETS
from settlepoint.csv_datasets_permit_limit import PERMIT_LIMIT_DATASETS
from settlepoint.csv_datasets_process import PROCESS_DATASETS
from settlepoint.csv_datasets_rehab import REHAB_DATASETS
from settlepoint.csv_datasets_resilience import RESILIENCE_DATASETS
from settlepoint.csv_datasets_sediment_dbp import SEDIMENT_DBP_DATASETS
from settlepoint.csv_datasets_sludge_logistics import LOGISTICS_DATASETS
from settlepoint.csv_datasets_storm_compliance import STORM_COMPLIANCE_DATASETS
from settlepoint.csv_datasets_toxicity import TOXICITY_DATASETS
from settlepoint.csv_datasets_trade_charging import TRADE_CHARGING_DATASETS
from settlepoint.errors import invalid
from settlepoint.store import Store

# dataset -> (columns, query with plant/since/until nullable parameters)
_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    **OPERATIONS_DATASETS,
    **RESILIENCE_DATASETS,
    **TRADE_CHARGING_DATASETS,
    **STORM_COMPLIANCE_DATASETS,
    **CARBON_ACCOUNTING_DATASETS,
    **LOGISTICS_DATASETS,
    **SEDIMENT_DBP_DATASETS,
    **TOXICITY_DATASETS,
    **OUTFALL_DATASETS,
    **PROCESS_DATASETS,
    **NETWORK_DATASETS,
    **REHAB_DATASETS,
    **PERMIT_LIMIT_DATASETS,
    **HYDRO_CAL_DATASETS,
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
