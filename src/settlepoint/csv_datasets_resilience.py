"""CSV dataset definitions for aeration, biosolids and resilience.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these with the
process and operations datasets into the closed export registry.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
RESILIENCE_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "blower_observations": (
        (
            "plant_code",
            "code",
            "blower_code",
            "observed_on",
            "airflow_nm3_h",
            "power_kw",
            "run_hours",
            "do_mg_l",
            "temperature_c",
            "flow_m3d",
            "bod_removed_kg",
            "nitrogen_removed_kg",
        ),
        "SELECT plant_code, code, blower_code, observed_on, airflow_nm3_h,"
        " power_kw, run_hours, do_mg_l, temperature_c, flow_m3d,"
        " bod_removed_kg, nitrogen_removed_kg FROM blower_observations"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR observed_on >= ?) AND (? IS NULL OR observed_on <= ?)"
        " ORDER BY observed_on, blower_code, code",
    ),
    "biosolids_qa": (
        (
            "plant_code",
            "code",
            "batch_code",
            "sampled_on",
            "route",
            "sample_kind",
            "dry_solids_pct",
            "volatile_solids_pct",
            "vs_reduction_pct",
            "e_coli_cfu_per_g_ds",
            "salmonella_detected",
            "cadmium_mg_kg_ds",
            "lead_mg_kg_ds",
            "zinc_mg_kg_ds",
            "copper_mg_kg_ds",
            "nitrogen_pct_ds",
            "phosphorus_pct_ds",
        ),
        "SELECT plant_code, code, batch_code, sampled_on, route, sample_kind,"
        " dry_solids_pct, volatile_solids_pct, vs_reduction_pct,"
        " e_coli_cfu_per_g_ds, salmonella_detected, cadmium_mg_kg_ds,"
        " lead_mg_kg_ds, zinc_mg_kg_ds, copper_mg_kg_ds, nitrogen_pct_ds,"
        " phosphorus_pct_ds FROM biosolids_qa_samples"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR sampled_on >= ?) AND (? IS NULL OR sampled_on <= ?)"
        " ORDER BY sampled_on, code",
    ),
    "flush_events": (
        (
            "plant_code",
            "catchment_code",
            "route_code",
            "code",
            "flushed_on",
            "water_volume_m3",
            "velocity_m_s",
            "sediment_removed_kg",
            "sediment_before_mm",
            "sediment_after_mm",
            "crew_hours",
            "cost_cents",
        ),
        "SELECT c.plant_code, r.catchment_code, e.route_code, e.code, e.flushed_on,"
        " e.water_volume_m3, e.velocity_m_s, e.sediment_removed_kg,"
        " e.sediment_before_mm, e.sediment_after_mm, e.crew_hours, e.cost_cents"
        " FROM flush_events e JOIN flush_routes r ON r.code = e.route_code"
        " JOIN catchments c ON c.code = r.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR e.flushed_on >= ?) AND (? IS NULL OR e.flushed_on <= ?)"
        " ORDER BY e.flushed_on, e.code",
    ),
    "fuel_deliveries": (
        (
            "plant_code",
            "tank_code",
            "code",
            "delivered_on",
            "invoiced_litres",
            "dipped_before_litres",
            "dipped_after_litres",
            "unit_cost_cents_per_litre",
            "supplier",
        ),
        "SELECT t.plant_code, d.tank_code, d.code, d.delivered_on, d.invoiced_litres,"
        " d.dipped_before_litres, d.dipped_after_litres,"
        " d.unit_cost_cents_per_litre, d.supplier"
        " FROM fuel_deliveries d JOIN fuel_tanks t ON t.code = d.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR d.delivered_on >= ?) AND (? IS NULL OR d.delivered_on <= ?)"
        " ORDER BY d.delivered_on, d.code",
    ),
    "fuel_readings": (
        ("plant_code", "tank_code", "code", "read_on", "level_litres"),
        "SELECT t.plant_code, r.tank_code, r.code, r.read_on, r.level_litres"
        " FROM fuel_readings r JOIN fuel_tanks t ON t.code = r.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR r.read_on >= ?) AND (? IS NULL OR r.read_on <= ?)"
        " ORDER BY r.read_on, r.code",
    ),
    "valorisation_dispatches": (
        (
            "plant_code",
            "code",
            "batch_code",
            "outlet_code",
            "route",
            "dispatched_on",
            "wet_tonnes",
            "revenue_cents",
            "avoided_landfill_cents",
            "gate_fee_cents",
            "haul_cost_cents",
            "net_cents",
            "status",
        ),
        "SELECT o.plant_code, d.code, d.batch_code, d.outlet_code, o.route,"
        " d.dispatched_on, d.wet_tonnes, d.revenue_cents, d.avoided_landfill_cents,"
        " d.gate_fee_cents, d.haul_cost_cents, d.net_cents, d.status"
        " FROM valorisation_dispatches d"
        " JOIN valorisation_outlets o ON o.code = d.outlet_code"
        " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR d.dispatched_on >= ?) AND (? IS NULL OR d.dispatched_on <= ?)"
        " ORDER BY d.dispatched_on, d.code",
    ),
    "reuse_assessments": (
        (
            "plant_code",
            "code",
            "scheme_code",
            "tier_code",
            "assessed_on",
            "supplied_m3",
            "demand_m3",
            "verdict",
            "worst_parameter",
            "worst_ratio_pct",
        ),
        "SELECT s.plant_code, a.code, a.scheme_code, s.tier_code, a.assessed_on,"
        " a.supplied_m3, a.demand_m3, a.verdict, a.worst_parameter, a.worst_ratio_pct"
        " FROM reuse_assessments a JOIN reuse_schemes s ON s.code = a.scheme_code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " AND (? IS NULL OR a.assessed_on >= ?) AND (? IS NULL OR a.assessed_on <= ?)"
        " ORDER BY a.assessed_on, a.code",
    ),
    "pump_optimisation_runs": (
        (
            "plant_code",
            "code",
            "station_code",
            "tariff_code",
            "run_on",
            "target_flow_m3h",
            "target_head_m",
            "hours",
            "speed_setpoint_pct",
            "predicted_energy_kwh",
            "volume_m3",
            "specific_energy_kwh_per_m3",
            "specific_energy_per_m_head",
            "baseline_energy_kwh",
            "savings_kwh",
            "savings_cents",
            "energy_cost_cents",
            "verdict",
        ),
        "SELECT s.plant_code, r.code, r.station_code, r.tariff_code, r.run_on,"
        " r.target_flow_m3h, r.target_head_m, r.hours, r.speed_setpoint_pct,"
        " r.predicted_energy_kwh, r.volume_m3, r.specific_energy_kwh_per_m3,"
        " r.specific_energy_per_m_head, r.baseline_energy_kwh, r.savings_kwh,"
        " r.savings_cents, r.energy_cost_cents, r.verdict"
        " FROM pump_optimisation_runs r JOIN pump_stations s ON s.code = r.station_code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " AND (? IS NULL OR r.run_on >= ?) AND (? IS NULL OR r.run_on <= ?)"
        " ORDER BY r.run_on, r.code",
    ),
    "chem_supply_deliveries": (
        (
            "plant_code",
            "code",
            "contract_code",
            "chemical_code",
            "supplier_code",
            "ordered_on",
            "promised_on",
            "delivered_on",
            "quantity",
            "accepted_qty",
            "status",
        ),
        "SELECT c.plant_code, d.code, d.contract_code, c.chemical_code,"
        " c.supplier_code, d.ordered_on, d.promised_on, d.delivered_on,"
        " d.quantity, d.accepted_qty, d.status"
        " FROM chem_supply_deliveries d"
        " JOIN chem_supply_contracts c ON c.code = d.contract_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR d.ordered_on >= ?) AND (? IS NULL OR d.ordered_on <= ?)"
        " ORDER BY d.ordered_on, d.code",
    ),
    "dispersion_runs": (
        (
            "plant_code",
            "code",
            "source_code",
            "receptor_code",
            "scenario_code",
            "run_on",
            "predicted_ou_m3",
            "predicted_h2s_ug_m3",
            "threshold_ou_m3",
            "odour_hours_pct",
            "exceeds_threshold",
        ),
        "SELECT plant_code, code, source_code, receptor_code, scenario_code, run_on,"
        " predicted_ou_m3, predicted_h2s_ug_m3, threshold_ou_m3, odour_hours_pct,"
        " exceeds_threshold FROM odour_dispersion_runs"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR run_on >= ?) AND (? IS NULL OR run_on <= ?)"
        " ORDER BY run_on, code",
    ),
    "trade_risk_assessments": (
        (
            "plant_code",
            "code",
            "consent_code",
            "customer_code",
            "assessed_on",
            "load_variability_cv",
            "compliance_breaches",
            "spill_count_12m",
            "total_score",
            "band",
            "next_inspection_on",
        ),
        "SELECT c.plant_code, a.code, a.consent_code, c.customer_code, a.assessed_on,"
        " a.load_variability_cv, a.compliance_breaches, a.spill_count_12m,"
        " a.total_score, a.band, a.next_inspection_on"
        " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR a.assessed_on >= ?) AND (? IS NULL OR a.assessed_on <= ?)"
        " ORDER BY a.assessed_on, a.code",
    ),
    "resilience_assessments": (
        (
            "plant_code",
            "code",
            "asset_code",
            "assessed_on",
            "consequence",
            "likelihood",
            "risk_score",
            "risk_band",
            "status",
        ),
        "SELECT plant_code, code, asset_code, assessed_on, consequence,"
        " likelihood, risk_score, risk_band, status FROM resilience_assessments"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR assessed_on >= ?) AND (? IS NULL OR assessed_on <= ?)"
        " ORDER BY assessed_on, code",
    ),
    "cctv_defects": (
        (
            "plant_code",
            "survey_code",
            "pipe_code",
            "surveyed_on",
            "code",
            "defect_code",
            "category",
            "severity",
            "chainage_m",
            "clock_position",
            "extent_pct",
        ),
        "SELECT c.plant_code, d.survey_code, s.pipe_code, s.surveyed_on,"
        " d.code, d.defect_code, d.category, d.severity, d.chainage_m,"
        " d.clock_position, d.extent_pct FROM cctv_defects d"
        " JOIN cctv_surveys s ON s.code = d.survey_code"
        " JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR s.surveyed_on >= ?) AND (? IS NULL OR s.surveyed_on <= ?)"
        " ORDER BY s.surveyed_on, d.survey_code, d.chainage_m, d.code",
    ),
    "lab_capacity_days": (
        (
            "plant_code",
            "code",
            "method_group",
            "day",
            "demand_samples",
            "completed_samples",
            "backlog_samples",
            "overtime_cents",
            "outsourced_samples",
            "outsource_cents",
        ),
        "SELECT plant_code, code, method_group, day, demand_samples,"
        " completed_samples, backlog_samples, overtime_cents,"
        " outsourced_samples, outsource_cents FROM lab_capacity_days"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR day >= ?) AND (? IS NULL OR day <= ?)"
        " ORDER BY day, method_group, code",
    ),
    "lab_validation_studies": (
        (
            "plant_code",
            "code",
            "method_code",
            "parameter",
            "studied_on",
            "kind",
            "replicates",
            "slope",
            "r_squared",
            "lod",
            "loq",
            "recovery_pct",
            "rsd_pct",
            "verdict",
        ),
        "SELECT m.plant_code, s.code, s.method_code, m.parameter, s.studied_on,"
        " s.kind, s.replicates, s.slope, s.r_squared, s.lod, s.loq,"
        " s.recovery_pct, s.rsd_pct, s.verdict"
        " FROM lab_validation_studies s JOIN lab_methods m ON m.code = s.method_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR s.studied_on >= ?) AND (? IS NULL OR s.studied_on <= ?)"
        " ORDER BY s.studied_on, s.code",
    ),
    "lab_qc_results": (
        (
            "plant_code",
            "code",
            "method_code",
            "parameter",
            "measured_on",
            "measured_value",
            "z_score",
            "verdict",
            "rules",
        ),
        "SELECT m.plant_code, q.code, q.method_code, m.parameter, q.measured_on,"
        " q.measured_value, q.z_score, q.verdict, q.rules"
        " FROM lab_qc_results q JOIN lab_methods m ON m.code = q.method_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR q.measured_on >= ?) AND (? IS NULL OR q.measured_on <= ?)"
        " ORDER BY q.measured_on, q.code",
    ),
}
