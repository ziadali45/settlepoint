"""Schema migrations 71-72: grit/screenings valorisation, reuse tiers."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        71,
        """
        CREATE TABLE valorisation_outlets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            route TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            distance_km REAL NOT NULL CHECK (distance_km >= 0),
            monthly_capacity_tonnes REAL NOT NULL
                CHECK (monthly_capacity_tonnes > 0),
            max_organic_pct REAL NOT NULL
                CHECK (max_organic_pct >= 0 AND max_organic_pct <= 100),
            max_contamination_pct REAL NOT NULL
                CHECK (max_contamination_pct >= 0 AND max_contamination_pct <= 100),
            max_moisture_pct REAL NOT NULL
                CHECK (max_moisture_pct >= 0 AND max_moisture_pct <= 100),
            revenue_cents_per_tonne INTEGER NOT NULL
                CHECK (revenue_cents_per_tonne >= 0),
            gate_fee_cents_per_tonne INTEGER NOT NULL
                CHECK (gate_fee_cents_per_tonne >= 0),
            haul_cents_per_tonne_km INTEGER NOT NULL
                CHECK (haul_cents_per_tonne_km >= 0),
            avoided_landfill_cents_per_tonne INTEGER NOT NULL
                CHECK (avoided_landfill_cents_per_tonne >= 0),
            contract_start TEXT,
            contract_end TEXT,
            created_at TEXT NOT NULL,
            CHECK (contract_start IS NULL OR contract_end IS NULL
                OR contract_end >= contract_start)
        );
        CREATE INDEX idx_valorisation_outlets_plant
            ON valorisation_outlets(plant_code, status, route);
        CREATE TABLE valorisation_batches (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            grit_unit_code TEXT REFERENCES grit_units(code),
            material TEXT NOT NULL,
            produced_on TEXT NOT NULL,
            inlet_wet_tonnes REAL NOT NULL CHECK (inlet_wet_tonnes > 0),
            washed_product_tonnes REAL NOT NULL
                CHECK (washed_product_tonnes >= 0),
            rejects_tonnes REAL NOT NULL CHECK (rejects_tonnes >= 0),
            moisture_pct REAL NOT NULL
                CHECK (moisture_pct >= 0 AND moisture_pct <= 100),
            organic_pct REAL NOT NULL
                CHECK (organic_pct >= 0 AND organic_pct <= 100),
            contamination_pct REAL NOT NULL
                CHECK (contamination_pct >= 0 AND contamination_pct <= 100),
            status TEXT NOT NULL DEFAULT 'stored',
            created_at TEXT NOT NULL,
            CHECK (washed_product_tonnes + rejects_tonnes <= inlet_wet_tonnes)
        );
        CREATE INDEX idx_valorisation_batches_plant
            ON valorisation_batches(plant_code, produced_on, material);
        CREATE TABLE valorisation_dispatches (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES valorisation_batches(code),
            outlet_code TEXT NOT NULL REFERENCES valorisation_outlets(code),
            dispatched_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            revenue_cents INTEGER NOT NULL CHECK (revenue_cents >= 0),
            avoided_landfill_cents INTEGER NOT NULL
                CHECK (avoided_landfill_cents >= 0),
            gate_fee_cents INTEGER NOT NULL CHECK (gate_fee_cents >= 0),
            haul_cost_cents INTEGER NOT NULL CHECK (haul_cost_cents >= 0),
            net_cents INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'accepted',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_valorisation_dispatches_batch
            ON valorisation_dispatches(batch_code, dispatched_on);
        CREATE INDEX idx_valorisation_dispatches_outlet
            ON valorisation_dispatches(outlet_code, dispatched_on, status);
        """,
    ),
    (
        72,
        """
        CREATE TABLE reuse_tiers (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            use_kind TEXT NOT NULL,
            quality_rank INTEGER NOT NULL CHECK (quality_rank > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_reuse_tiers_rank
            ON reuse_tiers(plant_code, use_kind, quality_rank);
        CREATE TABLE reuse_tier_limits (
            tier_code TEXT NOT NULL REFERENCES reuse_tiers(code),
            parameter TEXT NOT NULL,
            comparator TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (tier_code, parameter)
        );
        CREATE TABLE reuse_schemes (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            tier_code TEXT NOT NULL REFERENCES reuse_tiers(code),
            name TEXT NOT NULL,
            customer TEXT NOT NULL,
            use_kind TEXT NOT NULL,
            contracted_demand_m3d REAL NOT NULL
                CHECK (contracted_demand_m3d > 0),
            price_cents_per_m3 INTEGER NOT NULL
                CHECK (price_cents_per_m3 >= 0),
            status TEXT NOT NULL DEFAULT 'active',
            hold_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_reuse_schemes_plant
            ON reuse_schemes(plant_code, status, use_kind);
        CREATE TABLE reuse_assessments (
            code TEXT PRIMARY KEY,
            scheme_code TEXT NOT NULL REFERENCES reuse_schemes(code),
            assessed_on TEXT NOT NULL,
            supplied_m3 REAL NOT NULL CHECK (supplied_m3 >= 0),
            demand_m3 REAL NOT NULL CHECK (demand_m3 >= 0),
            verdict TEXT NOT NULL,
            worst_parameter TEXT,
            worst_ratio_pct REAL CHECK (worst_ratio_pct >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_reuse_assessments_scheme
            ON reuse_assessments(scheme_code, assessed_on);
        CREATE TABLE reuse_assessment_results (
            assessment_code TEXT NOT NULL REFERENCES reuse_assessments(code),
            parameter TEXT NOT NULL,
            measured_value REAL NOT NULL CHECK (measured_value >= 0),
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            comparator TEXT NOT NULL,
            ratio_pct REAL CHECK (ratio_pct >= 0),
            passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
            PRIMARY KEY (assessment_code, parameter)
        );
        CREATE TABLE reuse_incidents (
            code TEXT PRIMARY KEY,
            scheme_code TEXT NOT NULL REFERENCES reuse_schemes(code),
            opened_on TEXT NOT NULL,
            severity TEXT NOT NULL,
            kind TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            closed_on TEXT,
            resolution TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (closed_on IS NULL OR closed_on >= opened_on)
        );
        CREATE INDEX idx_reuse_incidents_scheme
            ON reuse_incidents(scheme_code, status, opened_on);
        """,
    ),
)
