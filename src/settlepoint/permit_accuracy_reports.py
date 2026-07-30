"""Headroom, risk-register and horizon reports for permit forecasts.

Reports read the latest issued run per in-force term so the
tightest consent is always the first line. Verification and
accuracy aggregation live in ``permit_accuracy``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import permit_percentile_model, permit_terms, specs
from settlepoint.store import Store

Row = dict[str, Any]


def _latest_runs(store: Store, plant: str | None, day: Any) -> list[Row]:
    terms = permit_terms.effective_terms(store, day.isoformat(), plant)
    entries: list[Row] = []
    for term in terms:
        run = store.query_one(
            "SELECT * FROM permit_percentile_runs WHERE term_code = ?"
            " AND status != 'superseded' ORDER BY as_of DESC, code DESC LIMIT 1",
            (term["code"],),
        )
        entries.append({"term": term, "run": run})
    return entries


def headroom_report(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Latest projected headroom per in-force term, tightest first."""
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    entries: list[Row] = []
    for pair in _latest_runs(store, plant, day):
        term, run = pair["term"], pair["run"]
        entries.append(
            {
                "term_code": term["code"],
                "permit_code": term["permit_code"],
                "plant_code": term["plant_code"],
                "parameter": term["parameter"],
                "limit_kind": term["limit_kind"],
                "limit_value": float(term["limit_value"]),
                "unit": term["unit"],
                "alert_threshold_value": round(
                    float(term["limit_value"]) * float(term["alert_fraction"]), 6
                ),
                "run_code": run["code"] if run else None,
                "run_as_of": run["as_of"] if run else None,
                "projected_value": run["projected_value"] if run else None,
                "headroom_pct": run["headroom_pct"] if run else None,
                "projected_ratio": run["projected_ratio"] if run else None,
                "risk_band": run["risk_band"] if run else "unknown",
                "partial": run is None or run["projected_value"] is None,
            }
        )
    entries.sort(
        key=lambda entry: (
            entry["headroom_pct"] is None,
            float(entry["headroom_pct"]) if entry["headroom_pct"] is not None else 0.0,
            str(entry["term_code"]),
        )
    )
    return {
        "as_of": day.isoformat(),
        "plant_code": plant,
        "entries": entries,
        "tightest": entries[0] if entries else None,
        "partial": not entries or any(entry["partial"] for entry in entries),
    }


def risk_register(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Breach-risk scoring per consent: worst in-force term per permit.

    A permit's score is its worst term's projected ratio, stated
    with the basis of that run, so the register never averages a
    critical determinand away behind comfortable ones.
    """
    report = headroom_report(store, plant_code, as_of)
    by_permit: dict[str, list[Row]] = {}
    for entry in report["entries"]:
        by_permit.setdefault(str(entry["permit_code"]), []).append(entry)
    band_rank = {band: index for index, band in enumerate(permit_percentile_model.RISK_BANDS)}
    permits: list[Row] = []
    for permit_code, entries in by_permit.items():
        worst = min(
            entries,
            key=lambda entry: (
                band_rank[str(entry["risk_band"])],
                entry["headroom_pct"] is None,
                float(entry["headroom_pct"]) if entry["headroom_pct"] is not None else 0.0,
            ),
        )
        counts = dict.fromkeys(permit_percentile_model.RISK_BANDS, 0)
        for entry in entries:
            counts[str(entry["risk_band"])] += 1
        permits.append(
            {
                "permit_code": permit_code,
                "plant_code": worst["plant_code"],
                "terms": len(entries),
                "worst_term_code": worst["term_code"],
                "worst_parameter": worst["parameter"],
                "risk_band": worst["risk_band"],
                "projected_ratio": worst["projected_ratio"],
                "headroom_pct": worst["headroom_pct"],
                "basis": (
                    f"worst of {len(entries)} in-force terms by projected "
                    f"ratio to limit ({worst['parameter']})"
                ),
                "band_counts": counts,
                "partial": any(entry["partial"] for entry in entries),
            }
        )
    permits.sort(
        key=lambda row: (
            band_rank[str(row["risk_band"])],
            row["headroom_pct"] is None,
            float(row["headroom_pct"]) if row["headroom_pct"] is not None else 0.0,
            str(row["permit_code"]),
        )
    )
    open_alerts = store.query_one_required(
        "SELECT COUNT(*) AS n FROM permit_forecast_alerts WHERE status = 'open'"
    )
    return {
        "as_of": report["as_of"],
        "plant_code": report["plant_code"],
        "permits": permits,
        "open_alerts": int(open_alerts["n"]),
        "partial": report["partial"],
    }
