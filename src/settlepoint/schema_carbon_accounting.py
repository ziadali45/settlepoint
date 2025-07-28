"""Schema migrations 91-92: carbon accounting depth.

91 adds the versioned emission-factor registry, per-plant annual
carbon budgets and the abatement project register. 92 adds realised
abatement savings and the frozen monthly carbon ledger with its
per-source lines, so a closed month keeps the factors it was closed
with even after the registry moves on.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        91,
        """
        CREATE TABLE emission_factors (
            code TEXT PRIMARY KEY,
            source_kind TEXT NOT NULL,
            chemical_code TEXT REFERENCES chemicals(code),
            factor_kg_per_unit REAL NOT NULL CHECK (factor_kg_per_unit >= 0),
            unit TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_until TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            supersedes_code TEXT REFERENCES emission_factors(code),
            source_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (effective_until IS NULL OR effective_until >= effective_from),
            CHECK ((source_kind = 'chemical') = (chemical_code IS NOT NULL))
        );
        CREATE INDEX idx_emission_factors_source
            ON emission_factors(source_kind, chemical_code, effective_from);
        CREATE TABLE carbon_budgets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            budget_year INTEGER NOT NULL CHECK (budget_year >= 2000 AND budget_year <= 2100),
            budget_kg REAL NOT NULL CHECK (budget_kg > 0),
            baseline_kg REAL CHECK (baseline_kg IS NULL OR baseline_kg > 0),
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_carbon_budgets_plant_year
            ON carbon_budgets(plant_code, budget_year);
        CREATE TABLE abatement_projects (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed',
            capex_cents INTEGER NOT NULL DEFAULT 0 CHECK (capex_cents >= 0),
            expected_kg_per_year REAL NOT NULL CHECK (expected_kg_per_year > 0),
            expected_saving_cents_per_year INTEGER NOT NULL DEFAULT 0
                CHECK (expected_saving_cents_per_year >= 0),
            starts_on TEXT,
            completed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (completed_on IS NULL OR starts_on IS NULL
                OR completed_on >= starts_on)
        );
        CREATE INDEX idx_abatement_projects_plant
            ON abatement_projects(plant_code, status, category);
        """,
    ),
    (
        92,
        """
        CREATE TABLE abatement_savings (
            code TEXT PRIMARY KEY,
            project_code TEXT NOT NULL REFERENCES abatement_projects(code),
            period_month TEXT NOT NULL,
            realised_kg REAL NOT NULL CHECK (realised_kg >= 0),
            saving_cents INTEGER NOT NULL DEFAULT 0 CHECK (saving_cents >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_abatement_savings_month
            ON abatement_savings(project_code, period_month);
        CREATE TABLE carbon_ledger_months (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            month_start TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'frozen',
            total_kg REAL NOT NULL CHECK (total_kg >= 0),
            purchased_electricity_kg REAL NOT NULL CHECK (purchased_electricity_kg >= 0),
            direct_fuels_kg REAL NOT NULL CHECK (direct_fuels_kg >= 0),
            chemical_embodied_kg REAL NOT NULL CHECK (chemical_embodied_kg >= 0),
            avoided_kg REAL NOT NULL CHECK (avoided_kg >= 0),
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            energy_readings INTEGER NOT NULL CHECK (energy_readings >= 0),
            partial INTEGER NOT NULL DEFAULT 0 CHECK (partial IN (0, 1)),
            factor_basis TEXT NOT NULL DEFAULT '',
            restates_code TEXT REFERENCES carbon_ledger_months(code),
            restatement_reason TEXT NOT NULL DEFAULT '',
            closed_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_carbon_ledger_frozen
            ON carbon_ledger_months(plant_code, month_start) WHERE status = 'frozen';
        CREATE INDEX idx_carbon_ledger_plant
            ON carbon_ledger_months(plant_code, month_start, status);
        CREATE TABLE carbon_ledger_lines (
            ledger_code TEXT NOT NULL REFERENCES carbon_ledger_months(code),
            source_key TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            chemical_code TEXT REFERENCES chemicals(code),
            consumption REAL NOT NULL CHECK (consumption >= 0),
            unit TEXT NOT NULL,
            factor_kg_per_unit REAL,
            factor_code TEXT REFERENCES emission_factors(code),
            basis TEXT NOT NULL,
            emissions_kg REAL NOT NULL CHECK (emissions_kg >= 0),
            PRIMARY KEY (ledger_code, source_key)
        );
        """,
    ),
)
