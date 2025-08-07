"""CSV dataset definitions for carbon accounting.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Ledger lines carry the frozen factor and
basis, so an exported month can be audited outside the tool.
"""

from __future__ import annotations

CARBON_ACCOUNTING_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "carbon_ledger": (
        (
            "plant_code",
            "code",
            "month_start",
            "status",
            "total_kg",
            "purchased_electricity_kg",
            "direct_fuels_kg",
            "chemical_embodied_kg",
            "avoided_kg",
            "flow_m3",
            "partial",
            "restates_code",
        ),
        "SELECT plant_code, code, month_start, status, total_kg,"
        " purchased_electricity_kg, direct_fuels_kg, chemical_embodied_kg,"
        " avoided_kg, flow_m3, partial, restates_code FROM carbon_ledger_months"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR month_start >= ?) AND (? IS NULL OR month_start <= ?)"
        " ORDER BY plant_code, month_start, code",
    ),
    "carbon_ledger_lines": (
        (
            "plant_code",
            "ledger_code",
            "month_start",
            "source_key",
            "source_kind",
            "chemical_code",
            "consumption",
            "unit",
            "factor_kg_per_unit",
            "factor_code",
            "basis",
            "emissions_kg",
        ),
        "SELECT m.plant_code, l.ledger_code, m.month_start, l.source_key,"
        " l.source_kind, l.chemical_code, l.consumption, l.unit,"
        " l.factor_kg_per_unit, l.factor_code, l.basis, l.emissions_kg"
        " FROM carbon_ledger_lines l"
        " JOIN carbon_ledger_months m ON m.code = l.ledger_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR m.month_start >= ?) AND (? IS NULL OR m.month_start <= ?)"
        " ORDER BY m.plant_code, m.month_start, l.source_key",
    ),
    "abatement_savings": (
        ("plant_code", "project_code", "code", "period_month", "realised_kg", "saving_cents"),
        "SELECT p.plant_code, s.project_code, s.code, s.period_month,"
        " s.realised_kg, s.saving_cents FROM abatement_savings s"
        " JOIN abatement_projects p ON p.code = s.project_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR s.period_month >= ?) AND (? IS NULL OR s.period_month <= ?)"
        " ORDER BY p.plant_code, s.period_month, s.code",
    ),
}
