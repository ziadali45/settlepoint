"""Schema migrations for blower optimisation and biosolids QA.

The two migration tuples below are the whole of this slice's DDL,
kept in one place so version renumbering at integration is a
two-number edit. Migration one registers blowers and their dated
dissolved-oxygen observations; migration two stores biosolids
quality samples and the release decisions taken on them.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        71,
        """
        CREATE TABLE blowers (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            basin TEXT NOT NULL DEFAULT '',
            rated_airflow_nm3_h REAL NOT NULL CHECK (rated_airflow_nm3_h > 0),
            rated_power_kw REAL NOT NULL CHECK (rated_power_kw > 0),
            min_turndown_pct REAL NOT NULL
                CHECK (min_turndown_pct > 0 AND min_turndown_pct <= 100),
            design_ote_pct REAL NOT NULL
                CHECK (design_ote_pct > 0 AND design_ote_pct <= 100),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_blowers_plant ON blowers(plant_code, status, code);
        CREATE TABLE blower_observations (
            code TEXT PRIMARY KEY,
            blower_code TEXT NOT NULL REFERENCES blowers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            observed_on TEXT NOT NULL,
            airflow_nm3_h REAL NOT NULL CHECK (airflow_nm3_h >= 0),
            power_kw REAL NOT NULL CHECK (power_kw >= 0),
            run_hours REAL NOT NULL CHECK (run_hours > 0 AND run_hours <= 24),
            do_mg_l REAL NOT NULL CHECK (do_mg_l >= 0 AND do_mg_l <= 20),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            bod_removed_kg REAL NOT NULL CHECK (bod_removed_kg >= 0),
            nitrogen_removed_kg REAL NOT NULL CHECK (nitrogen_removed_kg >= 0),
            tariff_millicents_per_kwh INTEGER NOT NULL
                CHECK (tariff_millicents_per_kwh >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (blower_code, observed_on)
        );
        CREATE INDEX idx_blower_observations_plant
            ON blower_observations(plant_code, observed_on, blower_code);
        """,
    ),
    (
        72,
        """
        CREATE TABLE biosolids_qa_samples (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            sampled_on TEXT NOT NULL,
            route TEXT NOT NULL,
            sample_kind TEXT NOT NULL DEFAULT 'initial',
            supersedes_code TEXT REFERENCES biosolids_qa_samples(code),
            dry_solids_pct REAL NOT NULL
                CHECK (dry_solids_pct > 0 AND dry_solids_pct <= 100),
            volatile_solids_pct REAL NOT NULL
                CHECK (volatile_solids_pct >= 0 AND volatile_solids_pct <= 100),
            vs_reduction_pct REAL
                CHECK (vs_reduction_pct >= 0 AND vs_reduction_pct <= 100),
            e_coli_cfu_per_g_ds REAL NOT NULL CHECK (e_coli_cfu_per_g_ds >= 0),
            salmonella_detected INTEGER NOT NULL
                CHECK (salmonella_detected IN (0, 1)),
            cadmium_mg_kg_ds REAL NOT NULL CHECK (cadmium_mg_kg_ds >= 0),
            lead_mg_kg_ds REAL NOT NULL CHECK (lead_mg_kg_ds >= 0),
            zinc_mg_kg_ds REAL NOT NULL CHECK (zinc_mg_kg_ds >= 0),
            copper_mg_kg_ds REAL NOT NULL CHECK (copper_mg_kg_ds >= 0),
            nickel_mg_kg_ds REAL NOT NULL CHECK (nickel_mg_kg_ds >= 0),
            mercury_mg_kg_ds REAL NOT NULL CHECK (mercury_mg_kg_ds >= 0),
            nitrogen_pct_ds REAL NOT NULL
                CHECK (nitrogen_pct_ds >= 0 AND nitrogen_pct_ds <= 100),
            phosphorus_pct_ds REAL NOT NULL
                CHECK (phosphorus_pct_ds >= 0 AND phosphorus_pct_ds <= 100),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_biosolids_qa_batch
            ON biosolids_qa_samples(batch_code, sampled_on);
        CREATE INDEX idx_biosolids_qa_plant
            ON biosolids_qa_samples(plant_code, sampled_on, route);
        CREATE TABLE biosolids_batch_decisions (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            sample_code TEXT NOT NULL REFERENCES biosolids_qa_samples(code),
            decision TEXT NOT NULL,
            decided_on TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_biosolids_decisions_batch
            ON biosolids_batch_decisions(batch_code, decided_on);
        """,
    ),
)
