"""Database schema migrations, append-only and contiguity-checked.

Each entry is ``(version, sql)``; ``store`` applies missing versions in
order, each inside its own transaction. Never edit a shipped migration:
add the next version instead, so existing databases upgrade cleanly.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE plants (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE process_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_m3d REAL NOT NULL CHECK (capacity_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_units_plant ON process_units(plant_code);
        CREATE TABLE assets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            criticality TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'operational',
            installed_on TEXT,
            next_service_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_assets_plant ON assets(plant_code);
        CREATE INDEX idx_assets_service ON assets(next_service_on);
        CREATE TABLE permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            authority TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permits_plant ON permits(plant_code);
        CREATE TABLE permit_limits (
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            PRIMARY KEY (permit_code, parameter, averaging)
        );
        CREATE TABLE samples (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            point TEXT NOT NULL,
            sampled_at TEXT NOT NULL,
            sampler TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_samples_plant_time ON samples(plant_code, sampled_at);
        CREATE TABLE lab_results (
            sample_code TEXT NOT NULL REFERENCES samples(code),
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (sample_code, parameter)
        );
        CREATE TABLE chemicals (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            unit TEXT NOT NULL,
            reorder_level REAL NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
            unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE TABLE chemical_stock (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            PRIMARY KEY (plant_code, chemical_code)
        );
        CREATE TABLE chemical_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plant_code TEXT NOT NULL,
            chemical_code TEXT NOT NULL,
            delta REAL NOT NULL,
            reason TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_movements_plant ON chemical_movements(plant_code, chemical_code);
        CREATE TABLE work_orders (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            title TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            due_on TEXT,
            assignee TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX idx_work_orders_status ON work_orders(status, due_on);
        CREATE TABLE incidents (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            title TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'minor',
            status TEXT NOT NULL DEFAULT 'open',
            description TEXT NOT NULL DEFAULT '',
            resolution TEXT NOT NULL DEFAULT '',
            opened_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE INDEX idx_incidents_plant ON incidents(plant_code, status);
        CREATE TABLE operators (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            licence_level TEXT NOT NULL DEFAULT 'operator',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE shifts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            operator_code TEXT NOT NULL REFERENCES operators(code),
            role TEXT NOT NULL DEFAULT 'operator',
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_shifts_operator ON shifts(operator_code, starts_at);
        CREATE INDEX idx_shifts_plant ON shifts(plant_code, starts_at);
        CREATE TABLE flow_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            reading_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            rainfall_mm REAL NOT NULL DEFAULT 0 CHECK (rainfall_mm >= 0),
            PRIMARY KEY (plant_code, reading_date)
        );
        CREATE TABLE customers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE invoices (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            total_cents INTEGER NOT NULL DEFAULT 0 CHECK (total_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_invoices_customer ON invoices(customer_code, status);
        CREATE TABLE invoice_lines (
            invoice_code TEXT NOT NULL REFERENCES invoices(code),
            line_no INTEGER NOT NULL,
            description TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity >= 0),
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            PRIMARY KEY (invoice_code, line_no)
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_code TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX idx_audit_entity ON audit_log(entity, entity_code);
        """,
    ),
    (
        2,
        """
        CREATE TABLE catchments (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            area_ha REAL NOT NULL CHECK (area_ha > 0),
            population_equivalent INTEGER NOT NULL DEFAULT 0
                CHECK (population_equivalent >= 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_catchments_plant ON catchments(plant_code);
        CREATE TABLE manholes (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            location TEXT NOT NULL DEFAULT '',
            depth_m REAL NOT NULL CHECK (depth_m > 0),
            cover_level_m REAL NOT NULL,
            invert_level_m REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'operational',
            created_at TEXT NOT NULL,
            CHECK (cover_level_m > invert_level_m)
        );
        CREATE INDEX idx_manholes_catchment ON manholes(catchment_code);
        CREATE TABLE pipe_segments (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            upstream_manhole_code TEXT NOT NULL REFERENCES manholes(code),
            downstream_manhole_code TEXT NOT NULL REFERENCES manholes(code),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            length_m REAL NOT NULL CHECK (length_m > 0),
            material TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_service',
            installed_on TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (upstream_manhole_code, downstream_manhole_code),
            CHECK (upstream_manhole_code != downstream_manhole_code)
        );
        CREATE INDEX idx_pipes_catchment ON pipe_segments(catchment_code);
        CREATE INDEX idx_pipes_upstream ON pipe_segments(upstream_manhole_code);
        CREATE INDEX idx_pipes_downstream ON pipe_segments(downstream_manhole_code);
        CREATE TABLE pipe_inspections (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            inspected_on TEXT NOT NULL,
            method TEXT NOT NULL,
            condition_grade INTEGER NOT NULL CHECK (condition_grade BETWEEN 1 AND 5),
            defects TEXT NOT NULL DEFAULT '',
            inspector TEXT NOT NULL,
            next_due_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_inspections_pipe ON pipe_inspections(pipe_code, inspected_on);
        CREATE INDEX idx_inspections_due ON pipe_inspections(next_due_on);
        CREATE TABLE overflow_events (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            manhole_code TEXT REFERENCES manholes(code),
            started_at TEXT NOT NULL,
            ended_at TEXT,
            estimated_volume_m3 REAL NOT NULL DEFAULT 0
                CHECK (estimated_volume_m3 >= 0),
            cause TEXT NOT NULL,
            receiving_water TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_overflows_catchment ON overflow_events(catchment_code, started_at);
        CREATE INDEX idx_overflows_status ON overflow_events(status);
        """,
    ),
    (
        3,
        """
        CREATE TABLE sludge_batches (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            produced_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            dry_solids_pct REAL NOT NULL
                CHECK (dry_solids_pct > 0 AND dry_solids_pct <= 100),
            status TEXT NOT NULL DEFAULT 'stored',
            disposal_route TEXT,
            disposed_on TEXT,
            contractor TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_plant ON sludge_batches(plant_code, produced_on);
        CREATE INDEX idx_sludge_status ON sludge_batches(status);
        CREATE TABLE energy_meters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            tariff_millicents_per_unit INTEGER NOT NULL DEFAULT 0
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_energy_meters_plant ON energy_meters(plant_code);
        CREATE TABLE energy_readings (
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            reading_date TEXT NOT NULL,
            consumption REAL NOT NULL CHECK (consumption >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            PRIMARY KEY (meter_code, reading_date)
        );
        CREATE INDEX idx_energy_readings_date ON energy_readings(reading_date);
        """,
    ),
    (
        4,
        """
        CREATE TABLE trade_consents (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            max_daily_flow_m3 REAL NOT NULL CHECK (max_daily_flow_m3 > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_consents_customer ON trade_consents(customer_code);
        CREATE INDEX idx_consents_plant ON trade_consents(plant_code, status);
        CREATE TABLE consent_limits (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, parameter)
        );
        CREATE TABLE consent_discharges (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            discharge_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            PRIMARY KEY (consent_code, discharge_date)
        );
        CREATE INDEX idx_discharges_date ON consent_discharges(discharge_date);
        CREATE TABLE consent_results (
            consent_code TEXT NOT NULL,
            discharge_date TEXT NOT NULL,
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, discharge_date, parameter),
            FOREIGN KEY (consent_code, discharge_date)
                REFERENCES consent_discharges(consent_code, discharge_date)
        );
        """,
    ),
    (
        5,
        """
        CREATE TABLE sampling_schedules (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            point TEXT NOT NULL,
            parameter TEXT NOT NULL,
            frequency_days INTEGER NOT NULL CHECK (frequency_days > 0),
            starts_on TEXT NOT NULL,
            next_due_on TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_schedules_plant ON sampling_schedules(plant_code, active);
        CREATE INDEX idx_schedules_due ON sampling_schedules(next_due_on);
        CREATE TABLE custody_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sample_code TEXT NOT NULL REFERENCES samples(code),
            handed_from TEXT NOT NULL,
            handed_to TEXT NOT NULL,
            handed_at TEXT NOT NULL,
            condition TEXT NOT NULL DEFAULT 'sealed',
            seal_code TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_custody_sample ON custody_events(sample_code, handed_at);
        """,
    ),
    (
        6,
        """
        ALTER TABLE assets ADD COLUMN purchase_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (purchase_cost_cents >= 0);
        ALTER TABLE assets ADD COLUMN residual_value_cents INTEGER NOT NULL DEFAULT 0
            CHECK (residual_value_cents >= 0);
        ALTER TABLE assets ADD COLUMN useful_life_years REAL
            CHECK (useful_life_years IS NULL OR useful_life_years > 0);
        ALTER TABLE assets ADD COLUMN replacement_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (replacement_cost_cents >= 0);
        """,
    ),
    (
        7,
        """
        CREATE TABLE permit_renewals (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            status TEXT NOT NULL DEFAULT 'draft',
            submitted_on TEXT,
            requested_expires_on TEXT NOT NULL,
            decision_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_renewals_permit ON permit_renewals(permit_code, status);
        CREATE TABLE operator_certifications (
            code TEXT PRIMARY KEY,
            operator_code TEXT NOT NULL REFERENCES operators(code),
            kind TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_certs_operator ON operator_certifications(operator_code);
        CREATE INDEX idx_certs_expiry ON operator_certifications(expires_on);
        """,
    ),
    (
        8,
        """
        CREATE TABLE sludge_manifests (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            carrier TEXT NOT NULL,
            vehicle TEXT NOT NULL DEFAULT '',
            destination TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'prepared',
            departed_at TEXT,
            arrived_at TEXT,
            received_wet_tonnes REAL
                CHECK (received_wet_tonnes IS NULL OR received_wet_tonnes >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_manifests_batch ON sludge_manifests(batch_code, status);
        """,
    ),
    (
        9,
        """
        CREATE TABLE energy_tariff_periods (
            code TEXT PRIMARY KEY,
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            starts_on TEXT NOT NULL,
            ends_on TEXT,
            tariff_millicents_per_unit INTEGER NOT NULL
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL,
            CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX idx_tariffs_meter ON energy_tariff_periods(meter_code, starts_on);
        """,
    ),
    (
        10,
        """
        CREATE TABLE actor_roles (
            actor TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        11,
        """
        CREATE TABLE dosing_targets (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            target_mg_per_l REAL NOT NULL CHECK (target_mg_per_l > 0),
            tolerance_pct REAL NOT NULL CHECK (tolerance_pct >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, chemical_code)
        );
        """,
    ),
    (
        12,
        """
        CREATE TABLE storm_events (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            rainfall_mm REAL NOT NULL DEFAULT 0 CHECK (rainfall_mm >= 0),
            peak_flow_m3d REAL CHECK (peak_flow_m3d IS NULL OR peak_flow_m3d >= 0),
            status TEXT NOT NULL DEFAULT 'forecast',
            created_at TEXT NOT NULL,
            CHECK (ended_at IS NULL OR ended_at > started_at)
        );
        CREATE INDEX idx_storms_plant ON storm_events(plant_code, started_at);
        CREATE INDEX idx_storms_status ON storm_events(status);
        """,
    ),
    (
        13,
        """
        CREATE TABLE consent_tariffs (
            consent_code TEXT PRIMARY KEY REFERENCES trade_consents(code),
            fixed_cents INTEGER NOT NULL DEFAULT 0 CHECK (fixed_cents >= 0),
            reception_cents_per_m3 INTEGER NOT NULL DEFAULT 0
                CHECK (reception_cents_per_m3 >= 0),
            volume_cents_per_m3 INTEGER NOT NULL DEFAULT 0
                CHECK (volume_cents_per_m3 >= 0),
            bod_cents_per_kg INTEGER NOT NULL DEFAULT 0 CHECK (bod_cents_per_kg >= 0),
            ss_cents_per_kg INTEGER NOT NULL DEFAULT 0 CHECK (ss_cents_per_kg >= 0),
            reference_bod_mg_l REAL NOT NULL DEFAULT 300 CHECK (reference_bod_mg_l > 0),
            reference_ss_mg_l REAL NOT NULL DEFAULT 400 CHECK (reference_ss_mg_l > 0),
            exceedance_surcharge_pct REAL NOT NULL DEFAULT 0
                CHECK (exceedance_surcharge_pct >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE consent_charges (
            code TEXT PRIMARY KEY,
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            volume_m3 REAL NOT NULL CHECK (volume_m3 >= 0),
            bod_kg REAL NOT NULL CHECK (bod_kg >= 0),
            ss_kg REAL NOT NULL CHECK (ss_kg >= 0),
            fixed_cents INTEGER NOT NULL CHECK (fixed_cents >= 0),
            variable_cents INTEGER NOT NULL CHECK (variable_cents >= 0),
            surcharge_cents INTEGER NOT NULL DEFAULT 0 CHECK (surcharge_cents >= 0),
            total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
            status TEXT NOT NULL DEFAULT 'draft',
            invoice_code TEXT REFERENCES invoices(code),
            created_at TEXT NOT NULL,
            UNIQUE (consent_code, period_start, period_end),
            CHECK (period_end >= period_start)
        );
        CREATE INDEX idx_charges_consent ON consent_charges(consent_code, period_start);
        """,
    ),
    (
        14,
        """
        CREATE TABLE spc_baselines (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            point TEXT NOT NULL,
            parameter TEXT NOT NULL,
            mean_value REAL NOT NULL,
            stddev_value REAL NOT NULL CHECK (stddev_value >= 0),
            sample_count INTEGER NOT NULL CHECK (sample_count > 0),
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            set_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, point, parameter),
            CHECK (window_end >= window_start)
        );
        """,
    ),
    (
        15,
        """
        ALTER TABLE work_orders ADD COLUMN estimate_cents INTEGER NOT NULL DEFAULT 0
            CHECK (estimate_cents >= 0);
        CREATE TABLE work_order_labour (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_code TEXT NOT NULL REFERENCES work_orders(code),
            operator_code TEXT REFERENCES operators(code),
            worked_on TEXT NOT NULL,
            hours REAL NOT NULL CHECK (hours > 0),
            rate_cents_per_hour INTEGER NOT NULL CHECK (rate_cents_per_hour >= 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_wo_labour_order ON work_order_labour(work_order_code);
        CREATE TABLE work_order_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_code TEXT NOT NULL REFERENCES work_orders(code),
            description TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity > 0),
            unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            supplier TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_wo_parts_order ON work_order_parts(work_order_code);
        """,
    ),
    (
        16,
        """
        ALTER TABLE invoices ADD COLUMN due_on TEXT;
        ALTER TABLE invoices ADD COLUMN paid_cents INTEGER NOT NULL DEFAULT 0
            CHECK (paid_cents >= 0);
        CREATE TABLE invoice_payments (
            code TEXT PRIMARY KEY,
            invoice_code TEXT NOT NULL REFERENCES invoices(code),
            paid_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL DEFAULT 'bank_transfer',
            reference TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_payments_invoice ON invoice_payments(invoice_code, paid_on);
        """,
    ),
    (
        17,
        """
        CREATE TABLE alarms (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            severity TEXT NOT NULL DEFAULT 'medium',
            source TEXT NOT NULL,
            message TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            raised_at TEXT NOT NULL,
            acknowledged_at TEXT,
            acknowledged_by TEXT NOT NULL DEFAULT '',
            cleared_at TEXT,
            cleared_by TEXT NOT NULL DEFAULT '',
            shelved_until TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_alarms_plant_status ON alarms(plant_code, status, raised_at);
        """,
    ),
    (
        18,
        """
        CREATE TABLE condition_assessments (
            code TEXT PRIMARY KEY,
            asset_code TEXT NOT NULL REFERENCES assets(code),
            assessed_on TEXT NOT NULL,
            grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5),
            inspector TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_condition_asset
            ON condition_assessments(asset_code, assessed_on);
        """,
    ),
    (
        19,
        """
        CREATE TABLE shift_handovers (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            shift_on TEXT NOT NULL,
            shift_name TEXT NOT NULL DEFAULT 'day',
            outgoing TEXT NOT NULL,
            incoming TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            open_issues TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            acknowledged_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_handovers_plant ON shift_handovers(plant_code, shift_on);
        """,
    ),
    (
        20,
        """
        CREATE TABLE purchase_orders (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            supplier TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            ordered_on TEXT,
            expected_on TEXT,
            received_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE purchase_order_lines (
            order_code TEXT NOT NULL REFERENCES purchase_orders(code),
            line_no INTEGER NOT NULL,
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL CHECK (quantity > 0),
            unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
            received_quantity REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (order_code, line_no)
        );
        """,
    ),
    (
        21,
        """
        CREATE TABLE corrective_actions (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            incident_code TEXT REFERENCES incidents(code),
            title TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT '',
            due_on TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            completed_on TEXT,
            evidence TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_actions_plant ON corrective_actions(plant_code, status);
        """,
    ),
    (
        22,
        """
        CREATE TABLE budgets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            category TEXT NOT NULL,
            period TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            created_at TEXT NOT NULL,
            UNIQUE (plant_code, category, period)
        );
        CREATE TABLE budget_actuals (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            category TEXT NOT NULL,
            spent_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_actuals_plant
            ON budget_actuals(plant_code, category, spent_on);
        """,
    ),
    (
        23,
        """
        CREATE TABLE sensors (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            parameter TEXT NOT NULL,
            unit TEXT NOT NULL,
            low_threshold REAL,
            high_threshold REAL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE sensor_readings (
            sensor_code TEXT NOT NULL REFERENCES sensors(code),
            recorded_at TEXT NOT NULL,
            value REAL NOT NULL,
            quality TEXT NOT NULL DEFAULT 'good',
            PRIMARY KEY (sensor_code, recorded_at)
        );
        CREATE INDEX idx_readings_sensor ON sensor_readings(sensor_code, recorded_at);
        """,
    ),
    (
        24,
        """
        CREATE TABLE tankers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            capacity_m3 REAL NOT NULL CHECK (capacity_m3 > 0),
            compartment_count INTEGER NOT NULL DEFAULT 1
                CHECK (compartment_count BETWEEN 1 AND 8),
            status TEXT NOT NULL DEFAULT 'available',
            home_plant_code TEXT REFERENCES plants(code),
            created_at TEXT NOT NULL
        );
        CREATE TABLE tanker_jobs (
            code TEXT PRIMARY KEY,
            tanker_code TEXT NOT NULL REFERENCES tankers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            kind TEXT NOT NULL,
            scheduled_on TEXT NOT NULL,
            window_start TEXT NOT NULL DEFAULT '08:00',
            window_end TEXT NOT NULL DEFAULT '16:00',
            volume_m3 REAL NOT NULL CHECK (volume_m3 > 0),
            actual_volume_m3 REAL CHECK (actual_volume_m3 IS NULL OR actual_volume_m3 >= 0),
            sludge_batch_code TEXT REFERENCES sludge_batches(code),
            chemical_code TEXT REFERENCES chemicals(code),
            destination TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned',
            completed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (window_end > window_start)
        );
        CREATE INDEX idx_tanker_jobs_day ON tanker_jobs(tanker_code, scheduled_on, status);
        CREATE INDEX idx_tanker_jobs_plant ON tanker_jobs(plant_code, scheduled_on);
        """,
    ),
    (
        25,
        """
        CREATE TABLE odour_complaints (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            received_at TEXT NOT NULL,
            complainant TEXT NOT NULL DEFAULT '',
            location TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'unknown',
            intensity INTEGER NOT NULL DEFAULT 3
                CHECK (intensity BETWEEN 1 AND 5),
            wind_direction TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            investigated_at TEXT,
            resolved_at TEXT,
            resolution TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_plant ON odour_complaints(plant_code, received_at);
        CREATE INDEX idx_odour_status ON odour_complaints(status, source);
        """,
    ),
    (
        26,
        """
        CREATE TABLE pump_runs (
            asset_code TEXT NOT NULL REFERENCES assets(code),
            run_date TEXT NOT NULL,
            run_hours REAL NOT NULL CHECK (run_hours >= 0 AND run_hours <= 24),
            starts INTEGER NOT NULL DEFAULT 0 CHECK (starts >= 0),
            volume_pumped_m3 REAL NOT NULL DEFAULT 0 CHECK (volume_pumped_m3 >= 0),
            energy_kwh REAL NOT NULL DEFAULT 0 CHECK (energy_kwh >= 0),
            PRIMARY KEY (asset_code, run_date)
        );
        CREATE INDEX idx_pump_runs_date ON pump_runs(run_date);
        """,
    ),
    (
        27,
        """
        CREATE TABLE land_fields (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            area_ha REAL NOT NULL CHECK (area_ha > 0),
            nitrogen_limit_kg_ha REAL NOT NULL DEFAULT 250
                CHECK (nitrogen_limit_kg_ha > 0),
            phosphorus_limit_kg_ha REAL NOT NULL DEFAULT 80
                CHECK (phosphorus_limit_kg_ha > 0),
            status TEXT NOT NULL DEFAULT 'available',
            created_at TEXT NOT NULL
        );
        CREATE TABLE field_applications (
            code TEXT PRIMARY KEY,
            field_code TEXT NOT NULL REFERENCES land_fields(code),
            sludge_batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            applied_on TEXT NOT NULL,
            dry_tonnes REAL NOT NULL CHECK (dry_tonnes > 0),
            nitrogen_pct REAL NOT NULL CHECK (nitrogen_pct >= 0 AND nitrogen_pct <= 100),
            phosphorus_pct REAL NOT NULL
                CHECK (phosphorus_pct >= 0 AND phosphorus_pct <= 100),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_applications_field ON field_applications(field_code, applied_on);
        """,
    ),
    (
        28,
        """
        CREATE TABLE qa_checks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            parameter TEXT NOT NULL,
            kind TEXT NOT NULL,
            checked_on TEXT NOT NULL,
            expected_value REAL NOT NULL CHECK (expected_value >= 0),
            measured_value REAL NOT NULL CHECK (measured_value >= 0),
            unit TEXT NOT NULL,
            analyst TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_qa_plant ON qa_checks(plant_code, checked_on);
        """,
    ),
    (
        29,
        """
        CREATE TABLE generator_tests (
            code TEXT PRIMARY KEY,
            asset_code TEXT NOT NULL REFERENCES assets(code),
            tested_on TEXT NOT NULL,
            load_pct REAL NOT NULL CHECK (load_pct >= 0 AND load_pct <= 110),
            duration_min REAL NOT NULL CHECK (duration_min > 0),
            fuel_litres REAL NOT NULL DEFAULT 0 CHECK (fuel_litres >= 0),
            fuel_tank_litres REAL CHECK (fuel_tank_litres > 0),
            started_ok INTEGER NOT NULL DEFAULT 1 CHECK (started_ok IN (0, 1)),
            transferred INTEGER NOT NULL DEFAULT 0 CHECK (transferred IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_gen_tests_asset ON generator_tests(asset_code, tested_on);
        """,
    ),
    (
        30,
        """
        CREATE TABLE entry_permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            work TEXT NOT NULL,
            entrants INTEGER NOT NULL CHECK (entrants >= 1),
            attendant TEXT NOT NULL,
            rescue_plan TEXT NOT NULL,
            oxygen_pct REAL NOT NULL CHECK (oxygen_pct >= 0 AND oxygen_pct <= 100),
            h2s_ppm REAL NOT NULL CHECK (h2s_ppm >= 0),
            lel_pct REAL NOT NULL CHECK (lel_pct >= 0 AND lel_pct <= 100),
            valid_from TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued',
            closed_at TEXT,
            close_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_entry_permits_plant ON entry_permits(plant_code, status);
        """,
    ),
    (
        31,
        """
        CREATE TABLE uv_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            uvt_pct REAL NOT NULL CHECK (uvt_pct > 0 AND uvt_pct <= 100),
            dose_mj_cm2 REAL NOT NULL CHECK (dose_mj_cm2 >= 0),
            lamps_on INTEGER NOT NULL CHECK (lamps_on >= 0),
            lamps_total INTEGER NOT NULL CHECK (lamps_total > 0),
            lamp_power_kw REAL NOT NULL DEFAULT 0 CHECK (lamp_power_kw >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        32,
        """
        CREATE TABLE screenings_loads (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            kind TEXT NOT NULL,
            removed_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            washed INTEGER NOT NULL DEFAULT 0 CHECK (washed IN (0, 1)),
            destination TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_screenings_plant ON screenings_loads(plant_code, removed_on);
        """,
    ),
    (
        33,
        """
        CREATE TABLE bund_inspections (
            code TEXT PRIMARY KEY,
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            inspected_on TEXT NOT NULL,
            bund_capacity_litres REAL NOT NULL CHECK (bund_capacity_litres > 0),
            largest_container_litres REAL NOT NULL
                CHECK (largest_container_litres > 0),
            integrity_ok INTEGER NOT NULL DEFAULT 1 CHECK (integrity_ok IN (0, 1)),
            rainwater_present INTEGER NOT NULL DEFAULT 0
                CHECK (rainwater_present IN (0, 1)),
            defects TEXT NOT NULL DEFAULT '',
            next_due_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_bund_chemical ON bund_inspections(chemical_code, inspected_on);
        """,
    ),
    (
        34,
        """
        CREATE TABLE septage_loads (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            haulier TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            received_on TEXT NOT NULL,
            volume_m3 REAL NOT NULL CHECK (volume_m3 > 0),
            bod_mg_l REAL CHECK (bod_mg_l >= 0),
            charge_cents INTEGER NOT NULL DEFAULT 0 CHECK (charge_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_septage_plant ON septage_loads(plant_code, received_on);
        """,
    ),
    (
        35,
        """
        CREATE TABLE flood_defences (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            crest_level_m REAL NOT NULL,
            design_flood_level_m REAL NOT NULL,
            condition_grade INTEGER NOT NULL DEFAULT 3
                CHECK (condition_grade BETWEEN 1 AND 5),
            last_inspected_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flood_plant ON flood_defences(plant_code);
        """,
    ),
    (
        36,
        """
        CREATE TABLE water_outlets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            kind TEXT NOT NULL,
            flush_interval_days INTEGER NOT NULL DEFAULT 7
                CHECK (flush_interval_days > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE outlet_flushes (
            code TEXT PRIMARY KEY,
            outlet_code TEXT NOT NULL REFERENCES water_outlets(code),
            flushed_on TEXT NOT NULL,
            temperature_c REAL CHECK (temperature_c >= 0 AND temperature_c <= 100),
            flushed_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flushes_outlet ON outlet_flushes(outlet_code, flushed_on);
        """,
    ),
    (
        37,
        """
        CREATE TABLE lifting_equipment (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            safe_working_load_kg REAL NOT NULL CHECK (safe_working_load_kg > 0),
            lifts_people INTEGER NOT NULL DEFAULT 0 CHECK (lifts_people IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE lifting_examinations (
            code TEXT PRIMARY KEY,
            equipment_code TEXT NOT NULL REFERENCES lifting_equipment(code),
            examined_on TEXT NOT NULL,
            examiner TEXT NOT NULL,
            result TEXT NOT NULL,
            defects TEXT NOT NULL DEFAULT '',
            next_due_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_exams_equipment
            ON lifting_examinations(equipment_code, examined_on);
        """,
    ),
    (
        38,
        """
        CREATE TABLE noise_readings (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            measured_on TEXT NOT NULL,
            period TEXT NOT NULL,
            laeq_db REAL NOT NULL CHECK (laeq_db >= 0 AND laeq_db <= 140),
            background_db REAL CHECK (background_db >= 0 AND background_db <= 140),
            source TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_noise_plant ON noise_readings(plant_code, measured_on);
        """,
    ),
    (
        39,
        """
        CREATE TABLE vibration_readings (
            code TEXT PRIMARY KEY,
            asset_code TEXT NOT NULL REFERENCES assets(code),
            measured_on TEXT NOT NULL,
            velocity_mm_s REAL NOT NULL CHECK (velocity_mm_s >= 0),
            bearing_temperature_c REAL
                CHECK (bearing_temperature_c >= 0 AND bearing_temperature_c <= 200),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_vibration_asset
            ON vibration_readings(asset_code, measured_on);
        """,
    ),
    (
        40,
        """
        CREATE TABLE fire_call_points (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            zone TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE fire_tests (
            code TEXT PRIMARY KEY,
            call_point_code TEXT NOT NULL REFERENCES fire_call_points(code),
            tested_on TEXT NOT NULL,
            result TEXT NOT NULL,
            sounder_ok INTEGER NOT NULL DEFAULT 1 CHECK (sounder_ok IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fire_tests_point ON fire_tests(call_point_code, tested_on);
        """,
    ),
    (
        41,
        """
        CREATE TABLE digester_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            feed_vs_kg REAL NOT NULL CHECK (feed_vs_kg >= 0),
            gas_m3 REAL NOT NULL CHECK (gas_m3 >= 0),
            methane_pct REAL NOT NULL CHECK (methane_pct >= 0 AND methane_pct <= 100),
            temperature_c REAL NOT NULL CHECK (temperature_c >= 0 AND temperature_c <= 80),
            volatile_acids_mg_l REAL CHECK (volatile_acids_mg_l >= 0),
            alkalinity_mg_l REAL CHECK (alkalinity_mg_l > 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        42,
        """
        CREATE TABLE chemical_deliveries (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            supplier TEXT NOT NULL,
            delivered_on TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity > 0),
            concentration_pct REAL NOT NULL
                CHECK (concentration_pct >= 0 AND concentration_pct <= 100),
            spec_min_pct REAL NOT NULL CHECK (spec_min_pct >= 0),
            spec_max_pct REAL NOT NULL CHECK (spec_max_pct <= 100),
            accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_deliveries_chemical
            ON chemical_deliveries(chemical_code, delivered_on);
        """,
    ),
    (
        43,
        """
        CREATE TABLE recycled_water (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            produced_m3 REAL NOT NULL CHECK (produced_m3 >= 0),
            used_process_m3 REAL NOT NULL DEFAULT 0 CHECK (used_process_m3 >= 0),
            used_irrigation_m3 REAL NOT NULL DEFAULT 0
                CHECK (used_irrigation_m3 >= 0),
            used_other_m3 REAL NOT NULL DEFAULT 0 CHECK (used_other_m3 >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        44,
        """
        CREATE TABLE chlorination_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            dose_mg_l REAL NOT NULL CHECK (dose_mg_l >= 0),
            residual_mg_l REAL NOT NULL CHECK (residual_mg_l >= 0),
            contact_minutes REAL NOT NULL CHECK (contact_minutes > 0),
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            ph REAL NOT NULL CHECK (ph >= 0 AND ph <= 14),
            dechlor_residual_mg_l REAL CHECK (dechlor_residual_mg_l >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        45,
        """
        CREATE TABLE dewatering_runs (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            feed_dry_tonnes REAL NOT NULL CHECK (feed_dry_tonnes > 0),
            cake_dry_tonnes REAL NOT NULL CHECK (cake_dry_tonnes >= 0),
            cake_solids_pct REAL NOT NULL
                CHECK (cake_solids_pct > 0 AND cake_solids_pct <= 100),
            polymer_kg REAL NOT NULL DEFAULT 0 CHECK (polymer_kg >= 0),
            run_hours REAL NOT NULL CHECK (run_hours > 0 AND run_hours <= 24),
            filtrate_solids_mg_l REAL CHECK (filtrate_solids_mg_l >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        46,
        """
        CREATE TABLE chp_runs (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            gas_m3 REAL NOT NULL CHECK (gas_m3 >= 0),
            methane_pct REAL NOT NULL
                CHECK (methane_pct >= 0 AND methane_pct <= 100),
            electricity_kwh REAL NOT NULL CHECK (electricity_kwh >= 0),
            heat_kwh REAL NOT NULL DEFAULT 0 CHECK (heat_kwh >= 0),
            run_hours REAL NOT NULL CHECK (run_hours > 0 AND run_hours <= 24),
            flare_m3 REAL NOT NULL DEFAULT 0 CHECK (flare_m3 >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        47,
        """
        CREATE TABLE nutrient_targets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            effective_from TEXT NOT NULL,
            tn_limit_mg_l REAL NOT NULL CHECK (tn_limit_mg_l > 0),
            tp_limit_mg_l REAL NOT NULL CHECK (tp_limit_mg_l > 0),
            ammonia_limit_mg_l REAL NOT NULL CHECK (ammonia_limit_mg_l > 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_nutrient_targets_plant
            ON nutrient_targets(plant_code, effective_from);
        CREATE TABLE nutrient_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            influent_tn_mg_l REAL NOT NULL CHECK (influent_tn_mg_l >= 0),
            effluent_tn_mg_l REAL NOT NULL CHECK (effluent_tn_mg_l >= 0),
            influent_ammonia_mg_l REAL NOT NULL
                CHECK (influent_ammonia_mg_l >= 0),
            effluent_ammonia_mg_l REAL NOT NULL
                CHECK (effluent_ammonia_mg_l >= 0),
            influent_tp_mg_l REAL NOT NULL CHECK (influent_tp_mg_l >= 0),
            effluent_tp_mg_l REAL NOT NULL CHECK (effluent_tp_mg_l >= 0),
            influent_cod_mg_l REAL CHECK (influent_cod_mg_l >= 0),
            temperature_c REAL NOT NULL DEFAULT 15
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            anoxic_do_mg_l REAL CHECK (anoxic_do_mg_l >= 0),
            aerobic_do_mg_l REAL CHECK (aerobic_do_mg_l >= 0),
            internal_recycle_ratio REAL
                CHECK (internal_recycle_ratio >= 0),
            carbon_dose_kg REAL NOT NULL DEFAULT 0
                CHECK (carbon_dose_kg >= 0),
            ferric_dose_kg REAL NOT NULL DEFAULT 0
                CHECK (ferric_dose_kg >= 0),
            alkalinity_mg_l REAL CHECK (alkalinity_mg_l >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        48,
        """
        CREATE TABLE storm_tanks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            capacity_m3 REAL NOT NULL CHECK (capacity_m3 > 0),
            surface_area_m2 REAL CHECK (surface_area_m2 > 0),
            max_emptying_rate_m3h REAL NOT NULL
                CHECK (max_emptying_rate_m3h > 0),
            empty_within_hours REAL NOT NULL DEFAULT 24
                CHECK (empty_within_hours > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE storm_tank_events (
            code TEXT PRIMARY KEY,
            tank_code TEXT NOT NULL REFERENCES storm_tanks(code),
            kind TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            volume_m3 REAL NOT NULL DEFAULT 0 CHECK (volume_m3 >= 0),
            level_before_m3 REAL NOT NULL DEFAULT 0
                CHECK (level_before_m3 >= 0),
            level_after_m3 REAL NOT NULL DEFAULT 0
                CHECK (level_after_m3 >= 0),
            rainfall_mm REAL CHECK (rainfall_mm >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_storm_tank_events_tank
            ON storm_tank_events(tank_code, started_at);
        """,
    ),
    (
        49,
        """
        CREATE TABLE flow_meters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            range_max_m3h REAL NOT NULL CHECK (range_max_m3h > 0),
            accuracy_pct REAL NOT NULL DEFAULT 2
                CHECK (accuracy_pct > 0 AND accuracy_pct <= 50),
            calibration_interval_days INTEGER NOT NULL DEFAULT 365
                CHECK (calibration_interval_days > 0),
            installed_on TEXT,
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE flow_meter_checks (
            code TEXT PRIMARY KEY,
            meter_code TEXT NOT NULL REFERENCES flow_meters(code),
            checked_on TEXT NOT NULL,
            check_kind TEXT NOT NULL,
            reference_m3h REAL NOT NULL CHECK (reference_m3h > 0),
            meter_m3h REAL NOT NULL CHECK (meter_m3h >= 0),
            result TEXT NOT NULL,
            technician TEXT NOT NULL DEFAULT '',
            next_due_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flow_meter_checks_meter
            ON flow_meter_checks(meter_code, checked_on);
        """,
    ),
    (
        50,
        """
        CREATE TABLE membrane_trains (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            membrane_area_m2 REAL NOT NULL CHECK (membrane_area_m2 > 0),
            design_flux_lmh REAL NOT NULL CHECK (design_flux_lmh > 0),
            max_tmp_kpa REAL NOT NULL CHECK (max_tmp_kpa > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE membrane_readings (
            train_code TEXT NOT NULL REFERENCES membrane_trains(code),
            read_on TEXT NOT NULL,
            permeate_m3 REAL NOT NULL CHECK (permeate_m3 >= 0),
            feed_m3 REAL NOT NULL CHECK (feed_m3 >= 0),
            tmp_kpa REAL NOT NULL CHECK (tmp_kpa >= 0),
            temperature_c REAL NOT NULL DEFAULT 20
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            run_hours REAL NOT NULL DEFAULT 24
                CHECK (run_hours > 0 AND run_hours <= 24),
            turbidity_ntu REAL CHECK (turbidity_ntu >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (train_code, read_on)
        );
        CREATE TABLE membrane_cleans (
            code TEXT PRIMARY KEY,
            train_code TEXT NOT NULL REFERENCES membrane_trains(code),
            cleaned_on TEXT NOT NULL,
            clean_kind TEXT NOT NULL,
            chemical TEXT NOT NULL DEFAULT '',
            permeability_before REAL CHECK (permeability_before >= 0),
            permeability_after REAL CHECK (permeability_after >= 0),
            downtime_hours REAL NOT NULL DEFAULT 0
                CHECK (downtime_hours >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_membrane_cleans_train
            ON membrane_cleans(train_code, cleaned_on);
        """,
    ),
    (
        51,
        """
        CREATE TABLE grease_traps (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            premises TEXT NOT NULL,
            trap_capacity_litres REAL NOT NULL
                CHECK (trap_capacity_litres > 0),
            service_interval_days INTEGER NOT NULL DEFAULT 90
                CHECK (service_interval_days > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE fog_inspections (
            code TEXT PRIMARY KEY,
            trap_code TEXT NOT NULL REFERENCES grease_traps(code),
            inspected_on TEXT NOT NULL,
            grease_depth_pct REAL NOT NULL
                CHECK (grease_depth_pct >= 0 AND grease_depth_pct <= 100),
            result TEXT NOT NULL,
            inspector TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fog_inspections_trap
            ON fog_inspections(trap_code, inspected_on);
        CREATE TABLE fog_services (
            code TEXT PRIMARY KEY,
            trap_code TEXT NOT NULL REFERENCES grease_traps(code),
            serviced_on TEXT NOT NULL,
            volume_removed_litres REAL NOT NULL
                CHECK (volume_removed_litres >= 0),
            contractor TEXT NOT NULL DEFAULT '',
            disposal_route TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fog_services_trap
            ON fog_services(trap_code, serviced_on);
        """,
    ),
    (
        52,
        """
        CREATE TABLE lining_projects (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            contractor TEXT NOT NULL DEFAULT '',
            budget_cents INTEGER NOT NULL DEFAULT 0
                CHECK (budget_cents >= 0),
            planned_start TEXT,
            planned_end TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE TABLE lining_runs (
            code TEXT PRIMARY KEY,
            project_code TEXT NOT NULL REFERENCES lining_projects(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            method TEXT NOT NULL,
            length_m REAL NOT NULL CHECK (length_m > 0),
            liner_diameter_mm INTEGER NOT NULL
                CHECK (liner_diameter_mm > 0),
            installed_on TEXT,
            cured_on TEXT,
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lining_runs_project
            ON lining_runs(project_code, status);
        CREATE TABLE lining_qa_tests (
            code TEXT PRIMARY KEY,
            run_code TEXT NOT NULL REFERENCES lining_runs(code),
            tested_on TEXT NOT NULL,
            test_kind TEXT NOT NULL,
            result TEXT NOT NULL,
            measured_value REAL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lining_qa_run
            ON lining_qa_tests(run_code, tested_on);
        """,
    ),
    (
        53,
        """
        CREATE TABLE lab_sla_policies (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            turnaround_hours REAL NOT NULL CHECK (turnaround_hours > 0),
            priority TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_sla_policies_plant
            ON lab_sla_policies(plant_code, priority, effective_from);
        CREATE TABLE lab_jobs (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            policy_code TEXT NOT NULL REFERENCES lab_sla_policies(code),
            sample_ref TEXT NOT NULL,
            parameter TEXT NOT NULL,
            priority TEXT NOT NULL,
            turnaround_hours REAL NOT NULL CHECK (turnaround_hours > 0),
            received_at TEXT NOT NULL,
            due_at TEXT NOT NULL,
            started_at TEXT,
            reported_at TEXT,
            cancelled_at TEXT,
            status TEXT NOT NULL DEFAULT 'received',
            analyst TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_jobs_plant
            ON lab_jobs(plant_code, status, due_at);
        """,
    ),
    (
        54,
        """
        CREATE TABLE sludge_age_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            basin_volume_m3 REAL NOT NULL CHECK (basin_volume_m3 > 0),
            mlss_mg_l REAL NOT NULL CHECK (mlss_mg_l >= 0),
            mlvss_mg_l REAL CHECK (mlvss_mg_l >= 0),
            waste_flow_m3d REAL NOT NULL CHECK (waste_flow_m3d >= 0),
            waste_solids_mg_l REAL CHECK (waste_solids_mg_l >= 0),
            effluent_flow_m3d REAL NOT NULL CHECK (effluent_flow_m3d >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            influent_bod_kg REAL CHECK (influent_bod_kg >= 0),
            ras_flow_m3d REAL CHECK (ras_flow_m3d >= 0),
            ras_solids_mg_l REAL CHECK (ras_solids_mg_l >= 0),
            svi_ml_g REAL CHECK (svi_ml_g >= 0),
            temperature_c REAL NOT NULL DEFAULT 15
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        55,
        """
        CREATE TABLE clarifiers (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            surface_area_m2 REAL NOT NULL CHECK (surface_area_m2 > 0),
            depth_m REAL CHECK (depth_m > 0),
            max_sor_m_h REAL NOT NULL DEFAULT 1.5 CHECK (max_sor_m_h > 0),
            max_solids_loading_kg_m2_h REAL NOT NULL DEFAULT 6
                CHECK (max_solids_loading_kg_m2_h > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE clarifier_readings (
            clarifier_code TEXT NOT NULL REFERENCES clarifiers(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            ras_flow_m3d REAL NOT NULL DEFAULT 0 CHECK (ras_flow_m3d >= 0),
            mlss_mg_l REAL NOT NULL CHECK (mlss_mg_l >= 0),
            blanket_depth_m REAL CHECK (blanket_depth_m >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            scraper_run_hours REAL CHECK (scraper_run_hours >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (clarifier_code, read_on)
        );
        """,
    ),
    (
        56,
        """
        CREATE TABLE tertiary_filters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'sand',
            media_area_m2 REAL NOT NULL CHECK (media_area_m2 > 0),
            max_filtration_rate_m_h REAL NOT NULL DEFAULT 10
                CHECK (max_filtration_rate_m_h > 0),
            max_headloss_m REAL NOT NULL DEFAULT 2.5
                CHECK (max_headloss_m > 0),
            target_tss_mg_l REAL NOT NULL DEFAULT 10
                CHECK (target_tss_mg_l > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE tertiary_filter_readings (
            filter_code TEXT NOT NULL REFERENCES tertiary_filters(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            influent_tss_mg_l REAL CHECK (influent_tss_mg_l >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            headloss_m REAL CHECK (headloss_m >= 0),
            turbidity_ntu REAL CHECK (turbidity_ntu >= 0),
            run_hours REAL CHECK (run_hours >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (filter_code, read_on)
        );
        CREATE TABLE tertiary_filter_backwashes (
            code TEXT PRIMARY KEY,
            filter_code TEXT NOT NULL REFERENCES tertiary_filters(code),
            washed_at TEXT NOT NULL,
            duration_min REAL NOT NULL CHECK (duration_min > 0),
            water_used_m3 REAL NOT NULL CHECK (water_used_m3 >= 0),
            headloss_before_m REAL CHECK (headloss_before_m >= 0),
            headloss_after_m REAL CHECK (headloss_after_m >= 0),
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        57,
        """
        CREATE TABLE primary_tanks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            surface_area_m2 REAL NOT NULL CHECK (surface_area_m2 > 0),
            volume_m3 REAL CHECK (volume_m3 > 0),
            max_sor_m_h REAL NOT NULL DEFAULT 2 CHECK (max_sor_m_h > 0),
            min_tss_removal_pct REAL NOT NULL DEFAULT 50
                CHECK (min_tss_removal_pct >= 0 AND min_tss_removal_pct <= 100),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE primary_tank_readings (
            tank_code TEXT NOT NULL REFERENCES primary_tanks(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            influent_tss_mg_l REAL CHECK (influent_tss_mg_l >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            influent_bod_mg_l REAL CHECK (influent_bod_mg_l >= 0),
            effluent_bod_mg_l REAL CHECK (effluent_bod_mg_l >= 0),
            sludge_withdrawn_m3 REAL NOT NULL DEFAULT 0
                CHECK (sludge_withdrawn_m3 >= 0),
            sludge_solids_pct REAL CHECK (sludge_solids_pct >= 0),
            blanket_depth_m REAL CHECK (blanket_depth_m >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (tank_code, read_on)
        );
        """,
    ),
    (
        58,
        """
        CREATE TABLE thickeners (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'gravity',
            surface_area_m2 REAL CHECK (surface_area_m2 > 0),
            max_solids_loading_kg_m2_d REAL CHECK (max_solids_loading_kg_m2_d > 0),
            target_thickened_pct REAL NOT NULL DEFAULT 5
                CHECK (target_thickened_pct > 0 AND target_thickened_pct <= 100),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE thickener_readings (
            thickener_code TEXT NOT NULL REFERENCES thickeners(code),
            read_on TEXT NOT NULL,
            feed_flow_m3d REAL NOT NULL CHECK (feed_flow_m3d >= 0),
            feed_solids_pct REAL NOT NULL CHECK (feed_solids_pct >= 0),
            thickened_flow_m3d REAL CHECK (thickened_flow_m3d >= 0),
            thickened_solids_pct REAL CHECK (thickened_solids_pct >= 0),
            supernatant_tss_mg_l REAL CHECK (supernatant_tss_mg_l >= 0),
            polymer_kg REAL NOT NULL DEFAULT 0 CHECK (polymer_kg >= 0),
            run_hours REAL CHECK (run_hours >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (thickener_code, read_on)
        );
        """,
    ),
    (
        59,
        """
        CREATE TABLE training_courses (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            duration_hours REAL NOT NULL CHECK (duration_hours > 0),
            validity_months INTEGER NOT NULL CHECK (validity_months > 0),
            required_for_role TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE training_enrolments (
            code TEXT PRIMARY KEY,
            course_code TEXT NOT NULL REFERENCES training_courses(code),
            operator_code TEXT NOT NULL REFERENCES operators(code),
            booked_on TEXT NOT NULL,
            attended_on TEXT,
            score_pct REAL CHECK (score_pct >= 0 AND score_pct <= 100),
            status TEXT NOT NULL DEFAULT 'booked',
            expires_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_training_enrolments_operator
            ON training_enrolments(operator_code, course_code, status);
        CREATE INDEX idx_training_enrolments_expiry
            ON training_enrolments(status, expires_on);
        """,
    ),
    (
        60,
        """
        CREATE TABLE grit_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_grit_units_plant
            ON grit_units(plant_code, status);
        CREATE TABLE grit_readings (
            unit_code TEXT NOT NULL REFERENCES grit_units(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            grit_captured_kg REAL NOT NULL CHECK (grit_captured_kg >= 0),
            volatile_pct REAL NOT NULL
                CHECK (volatile_pct >= 0 AND volatile_pct <= 100),
            washwater_m3 REAL NOT NULL DEFAULT 0 CHECK (washwater_m3 >= 0),
            run_hours REAL NOT NULL DEFAULT 0
                CHECK (run_hours >= 0 AND run_hours <= 24),
            created_at TEXT NOT NULL,
            PRIMARY KEY (unit_code, read_on)
        );
        CREATE TABLE grit_removals (
            code TEXT PRIMARY KEY,
            unit_code TEXT NOT NULL REFERENCES grit_units(code),
            removed_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            disposal_route TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_grit_removals_unit
            ON grit_removals(unit_code, removed_on);
        """,
    ),
    (
        61,
        """
        CREATE TABLE return_liquor_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            centrate_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (centrate_flow_m3d >= 0),
            centrate_ammonia_mg_l REAL CHECK (centrate_ammonia_mg_l >= 0),
            supernatant_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (supernatant_flow_m3d >= 0),
            supernatant_ammonia_mg_l REAL
                CHECK (supernatant_ammonia_mg_l >= 0),
            thickener_liquor_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (thickener_liquor_flow_m3d >= 0),
            thickener_liquor_tss_mg_l REAL
                CHECK (thickener_liquor_tss_mg_l >= 0),
            influent_flow_m3d REAL CHECK (influent_flow_m3d >= 0),
            influent_ammonia_mg_l REAL CHECK (influent_ammonia_mg_l >= 0),
            balance_tank_level_pct REAL
                CHECK (balance_tank_level_pct >= 0
                    AND balance_tank_level_pct <= 100),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        62,
        """
        CREATE TABLE receiving_sites (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            watercourse TEXT NOT NULL,
            distance_downstream_m REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_sites_plant
            ON receiving_sites(plant_code, status, distance_downstream_m);
        CREATE TABLE receiving_limits (
            code TEXT PRIMARY KEY,
            site_code TEXT NOT NULL REFERENCES receiving_sites(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            direction TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_limits_site
            ON receiving_limits(site_code, parameter, effective_from);
        CREATE TABLE receiving_readings (
            code TEXT PRIMARY KEY,
            site_code TEXT NOT NULL REFERENCES receiving_sites(code),
            sampled_at TEXT NOT NULL,
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_readings_site
            ON receiving_readings(site_code, parameter, sampled_at);
        """,
    ),
    (
        63,
        """
        CREATE TABLE chp_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            capacity_kw REAL NOT NULL CHECK (capacity_kw > 0),
            min_load_pct REAL NOT NULL CHECK (min_load_pct > 0 AND min_load_pct <= 100),
            min_run_hours INTEGER NOT NULL CHECK (min_run_hours >= 1 AND min_run_hours <= 24),
            start_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (start_cost_cents >= 0),
            heat_ratio REAL NOT NULL CHECK (heat_ratio > 0 AND heat_ratio <= 3),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_chp_units_plant ON chp_units(plant_code, status);
        CREATE TABLE chp_unit_curve (
            unit_code TEXT NOT NULL REFERENCES chp_units(code),
            load_pct REAL NOT NULL CHECK (load_pct > 0 AND load_pct <= 100),
            efficiency_pct REAL NOT NULL
                CHECK (efficiency_pct > 0 AND efficiency_pct <= 70),
            PRIMARY KEY (unit_code, load_pct)
        );
        CREATE TABLE dispatch_plans (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            plan_on TEXT NOT NULL,
            gas_available_m3 REAL NOT NULL CHECK (gas_available_m3 >= 0),
            methane_pct REAL NOT NULL CHECK (methane_pct >= 0 AND methane_pct <= 100),
            heat_demand_kwh REAL NOT NULL CHECK (heat_demand_kwh >= 0),
            site_demand_kwh REAL NOT NULL CHECK (site_demand_kwh >= 0),
            import_millicents_per_kwh INTEGER NOT NULL
                CHECK (import_millicents_per_kwh >= 0),
            export_millicents_per_kwh INTEGER NOT NULL
                CHECK (export_millicents_per_kwh >= 0),
            peak_import_millicents_per_kwh INTEGER
                CHECK (peak_import_millicents_per_kwh >= 0),
            peak_start_hour INTEGER CHECK (peak_start_hour >= 0 AND peak_start_hour <= 23),
            peak_end_hour INTEGER CHECK (peak_end_hour >= 1 AND peak_end_hour <= 24),
            heat_value_millicents_per_kwh INTEGER NOT NULL
                CHECK (heat_value_millicents_per_kwh >= 0),
            generation_kwh REAL NOT NULL CHECK (generation_kwh >= 0),
            heat_useful_kwh REAL NOT NULL CHECK (heat_useful_kwh >= 0),
            unmet_heat_kwh REAL NOT NULL CHECK (unmet_heat_kwh >= 0),
            gas_used_m3 REAL NOT NULL CHECK (gas_used_m3 >= 0),
            import_kwh REAL NOT NULL CHECK (import_kwh >= 0),
            export_kwh REAL NOT NULL CHECK (export_kwh >= 0),
            start_count INTEGER NOT NULL CHECK (start_count >= 0),
            start_cost_cents INTEGER NOT NULL CHECK (start_cost_cents >= 0),
            import_cost_cents INTEGER NOT NULL CHECK (import_cost_cents >= 0),
            export_revenue_cents INTEGER NOT NULL CHECK (export_revenue_cents >= 0),
            heat_value_cents INTEGER NOT NULL CHECK (heat_value_cents >= 0),
            net_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_dispatch_plans_plant ON dispatch_plans(plant_code, plan_on);
        CREATE TABLE dispatch_slots (
            plan_code TEXT NOT NULL REFERENCES dispatch_plans(code),
            unit_code TEXT NOT NULL REFERENCES chp_units(code),
            hour INTEGER NOT NULL CHECK (hour >= 0 AND hour <= 23),
            load_kw REAL NOT NULL CHECK (load_kw > 0),
            electricity_kwh REAL NOT NULL CHECK (electricity_kwh > 0),
            heat_kwh REAL NOT NULL CHECK (heat_kwh >= 0),
            gas_m3 REAL NOT NULL CHECK (gas_m3 >= 0),
            PRIMARY KEY (plan_code, unit_code, hour)
        );
        CREATE TABLE dispatch_actuals (
            plan_code TEXT PRIMARY KEY REFERENCES dispatch_plans(code),
            gas_used_m3 REAL NOT NULL CHECK (gas_used_m3 >= 0),
            electricity_kwh REAL NOT NULL CHECK (electricity_kwh >= 0),
            heat_kwh REAL NOT NULL CHECK (heat_kwh >= 0),
            import_kwh REAL NOT NULL CHECK (import_kwh >= 0),
            export_kwh REAL NOT NULL CHECK (export_kwh >= 0),
            starts INTEGER NOT NULL CHECK (starts >= 0),
            start_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (start_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        64,
        """
        CREATE TABLE heat_sources (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_kw REAL NOT NULL CHECK (capacity_kw > 0),
            recovery_efficiency_pct REAL NOT NULL
                CHECK (recovery_efficiency_pct > 0 AND recovery_efficiency_pct <= 100),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_heat_sources_plant ON heat_sources(plant_code, status);
        CREATE TABLE heat_sinks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            demand_kw REAL NOT NULL CHECK (demand_kw > 0),
            priority INTEGER NOT NULL DEFAULT 3 CHECK (priority >= 1 AND priority <= 5),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_heat_sinks_plant ON heat_sinks(plant_code, status, priority);
        CREATE TABLE heat_days (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            ambient_temp_c REAL NOT NULL
                CHECK (ambient_temp_c >= -30 AND ambient_temp_c <= 50),
            jacket_kwh REAL NOT NULL DEFAULT 0 CHECK (jacket_kwh >= 0),
            exhaust_kwh REAL NOT NULL DEFAULT 0 CHECK (exhaust_kwh >= 0),
            effluent_kwh REAL NOT NULL DEFAULT 0 CHECK (effluent_kwh >= 0),
            sludge_demand_kwh REAL NOT NULL DEFAULT 0 CHECK (sludge_demand_kwh >= 0),
            building_demand_kwh REAL NOT NULL DEFAULT 0
                CHECK (building_demand_kwh >= 0),
            other_demand_kwh REAL NOT NULL DEFAULT 0 CHECK (other_demand_kwh >= 0),
            boiler_heat_kwh REAL NOT NULL DEFAULT 0 CHECK (boiler_heat_kwh >= 0),
            boiler_efficiency_pct REAL NOT NULL DEFAULT 85
                CHECK (boiler_efficiency_pct > 0 AND boiler_efficiency_pct <= 100),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
)

# The version a fully migrated database reports; bump with each new
# migration appended above.
SCHEMA_VERSION = 64
