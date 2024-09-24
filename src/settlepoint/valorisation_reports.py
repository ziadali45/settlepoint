"""Valorisation reporting: diversion, net value, trend and ranking.

Diversion is accepted non-landfill tonnage over all accepted
tonnage; revenue/avoided cost stay separate from gate/haul costs.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs, valorisation
from settlepoint.store import Store
from settlepoint.valorisation_batches import dispatch_row

Row = dict[str, Any]
_DISPATCH_SELECT = (
    "SELECT d.*, o.route, o.plant_code, b.material FROM valorisation_dispatches d"
    " JOIN valorisation_outlets o ON o.code = d.outlet_code"
    " JOIN valorisation_batches b ON b.code = d.batch_code"
)


def list_dispatches(
    store: Store,
    plant_code: str | None = None,
    batch_code: str | None = None,
    outlet_code: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    batch = specs.optional_code(batch_code, "batch")
    outlet = specs.optional_code(outlet_code, "outlet")
    checked = specs.optional_choice(status, valorisation.DISPATCH_STATUSES, "status")
    filters = (plant, plant, batch, batch, outlet, outlet, checked, checked)
    rows = store.query_all(
        _DISPATCH_SELECT
        + " WHERE (? IS NULL OR o.plant_code = ?) AND (? IS NULL OR d.batch_code = ?)"
        " AND (? IS NULL OR d.outlet_code = ?) AND (? IS NULL OR d.status = ?)"
        " AND (? IS NULL OR d.dispatched_on >= ?) AND (? IS NULL OR d.dispatched_on <= ?)"
        " ORDER BY d.dispatched_on DESC, d.code",
        (*filters, *specs.optional_date_range(since, until)),
    )
    return [dispatch_row(row) for row in rows]


def valorisation_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Mass balance, diversion and net value for one plant period."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    batches = store.query_one_required(
        "SELECT COUNT(*) AS batches, COALESCE(SUM(inlet_wet_tonnes), 0) AS inlet,"
        " COALESCE(SUM(washed_product_tonnes), 0) AS product,"
        " COALESCE(SUM(rejects_tonnes), 0) AS rejects"
        " FROM valorisation_batches WHERE plant_code = ?"
        " AND produced_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    grade_rows = store.query_all(
        "SELECT material, organic_pct, contamination_pct, washed_product_tonnes"
        " FROM valorisation_batches WHERE plant_code = ?"
        " AND produced_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    grades: dict[str, dict[str, Any]] = {}
    for row in grade_rows:
        grade = valorisation.grade_batch(
            str(row["material"]), float(row["organic_pct"]), float(row["contamination_pct"])
        )
        entry = grades.setdefault(grade, {"grade": grade, "batches": 0, "product_tonnes": 0.0})
        entry["batches"] += 1
        entry["product_tonnes"] = round(
            float(entry["product_tonnes"]) + float(row["washed_product_tonnes"]), 3
        )
    dispatch = store.query_one_required(
        "SELECT COUNT(*) AS dispatches,"
        " COALESCE(SUM(CASE WHEN d.status = 'accepted' THEN d.wet_tonnes ELSE 0 END), 0)"
        " AS accepted_tonnes,"
        " COALESCE(SUM(CASE WHEN d.status = 'accepted' AND o.route <> 'landfill'"
        " THEN d.wet_tonnes ELSE 0 END), 0) AS diverted_tonnes,"
        " COALESCE(SUM(CASE WHEN d.status = 'accepted' AND o.route = 'landfill'"
        " THEN d.wet_tonnes ELSE 0 END), 0) AS landfill_tonnes,"
        " COALESCE(SUM(CASE WHEN d.status = 'rejected' THEN 1 ELSE 0 END), 0) AS rejected_loads,"
        " COALESCE(SUM(d.revenue_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(d.avoided_landfill_cents), 0) AS avoided_cents,"
        " COALESCE(SUM(d.gate_fee_cents), 0) AS gate_cents,"
        " COALESCE(SUM(d.haul_cost_cents), 0) AS haul_cents,"
        " COALESCE(SUM(d.net_cents), 0) AS net_cents"
        " FROM valorisation_dispatches d"
        " JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " WHERE o.plant_code = ? AND d.dispatched_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    by_route = store.query_all(
        "SELECT o.route AS route, COUNT(*) AS dispatches,"
        " COALESCE(SUM(CASE WHEN d.status = 'accepted' THEN d.wet_tonnes ELSE 0 END), 0)"
        " AS accepted_tonnes, COALESCE(SUM(d.net_cents), 0) AS net_cents"
        " FROM valorisation_dispatches d"
        " JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " WHERE o.plant_code = ? AND d.dispatched_on BETWEEN ? AND ?"
        " GROUP BY o.route ORDER BY o.route",
        (plant["code"], start, end),
    )
    inlet = float(batches["inlet"])
    product = float(batches["product"])
    accepted = float(dispatch["accepted_tonnes"])
    diverted = float(dispatch["diverted_tonnes"])
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "batches": int(batches["batches"]),
        "inlet_wet_tonnes": round(inlet, 3),
        "washed_product_tonnes": round(product, 3),
        "rejects_tonnes": round(float(batches["rejects"]), 3),
        "process_loss_tonnes": round(inlet - product - float(batches["rejects"]), 3),
        "product_yield_pct": ranking.pct(product, inlet),
        "grades": [grades[grade] for grade in ("A", "B", "C", "reject") if grade in grades],
        "dispatches": int(dispatch["dispatches"]),
        "accepted_tonnes": round(accepted, 3),
        "diverted_tonnes": round(diverted, 3),
        "landfill_tonnes": round(float(dispatch["landfill_tonnes"]), 3),
        "diversion_pct": ranking.pct(diverted, accepted),
        "rejected_loads": int(dispatch["rejected_loads"]),
        "revenue_cents": int(dispatch["revenue_cents"]),
        "avoided_landfill_cents": int(dispatch["avoided_cents"]),
        "gate_fee_cents": int(dispatch["gate_cents"]),
        "haul_cost_cents": int(dispatch["haul_cents"]),
        "net_cents": int(dispatch["net_cents"]),
        "net_value": specs.format_money(int(dispatch["net_cents"])),
        "net_per_accepted_tonne": (
            specs.format_money(round(int(dispatch["net_cents"]) / accepted)) if accepted else None
        ),
        "by_route": [
            {
                "route": row["route"],
                "dispatches": int(row["dispatches"]),
                "accepted_tonnes": round(float(row["accepted_tonnes"]), 3),
                "net_cents": int(row["net_cents"]),
                "net_value": specs.format_money(int(row["net_cents"])),
            }
            for row in by_route
        ],
        "partial": int(batches["batches"]) == 0 and int(dispatch["dispatches"]) == 0,
    }


def valorisation_trend(store: Store, plant_code: str) -> Row:
    """Monthly product, diversion and net value for one plant."""
    plant = plants.get_plant(store, plant_code)
    batch_rows = store.query_all(
        "SELECT substr(produced_on, 1, 7) AS month, COUNT(*) AS batches,"
        " SUM(inlet_wet_tonnes) AS inlet, SUM(washed_product_tonnes) AS product"
        " FROM valorisation_batches WHERE plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    dispatch_rows = store.query_all(
        "SELECT substr(d.dispatched_on, 1, 7) AS month,"
        " SUM(CASE WHEN d.status = 'accepted' THEN d.wet_tonnes ELSE 0 END) AS accepted,"
        " SUM(CASE WHEN d.status = 'accepted' AND o.route <> 'landfill'"
        " THEN d.wet_tonnes ELSE 0 END) AS diverted,"
        " SUM(d.net_cents) AS net_cents, SUM(d.status = 'rejected') AS rejected_loads"
        " FROM valorisation_dispatches d"
        " JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " WHERE o.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months: dict[str, Row] = {}
    for row in batch_rows:
        months[str(row["month"])] = {
            "month": row["month"],
            "batches": int(row["batches"]),
            "inlet_wet_tonnes": round(float(row["inlet"]), 3),
            "washed_product_tonnes": round(float(row["product"]), 3),
            "product_yield_pct": ranking.pct(float(row["product"]), float(row["inlet"])),
            "accepted_tonnes": 0.0,
            "diverted_tonnes": 0.0,
            "diversion_pct": None,
            "rejected_loads": 0,
            "net_cents": 0,
            "net_value": "0.00",
        }
    for row in dispatch_rows:
        entry = months.setdefault(
            str(row["month"]),
            {
                "month": row["month"],
                "batches": 0,
                "inlet_wet_tonnes": 0.0,
                "washed_product_tonnes": 0.0,
                "product_yield_pct": None,
            },
        )
        entry["accepted_tonnes"] = round(float(row["accepted"]), 3)
        entry["diverted_tonnes"] = round(float(row["diverted"]), 3)
        entry["diversion_pct"] = ranking.pct(float(row["diverted"]), float(row["accepted"]))
        entry["rejected_loads"] = int(row["rejected_loads"])
        entry["net_cents"] = int(row["net_cents"])
        entry["net_value"] = specs.format_money(int(row["net_cents"]))
    entries = [months[month] for month in sorted(months)]
    return {
        "plant_code": plant["code"],
        "months": entries,
        **ranking.best_worst_months(entries, "diversion_pct"),
    }


def compare_valorisation(store: Store, since: str, until: str) -> Row:
    """Rank plants by diversion share over a shared period."""
    return ranking.compare_plants(
        store, since, until, valorisation_summary, "diversion_pct", "best_diversion"
    )
