"""Actor roles and write permissions.

The actor name is attribution, not authentication (see SECURITY.md):
anyone with shell access can pass any ``--actor``. Roles therefore
guard against accidents and casual misuse inside a trusted team, not
against a hostile local user. Until the first role is assigned the
database is in open bootstrap mode; assigning the first admin turns
enforcement on, and from then on unassigned actors can do nothing.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from settlepoint import specs
from settlepoint.errors import DomainError, conflict, invalid
from settlepoint.store import Store, require_actor

ROLE_RANK = {"viewer": 0, "operator": 1, "supervisor": 2, "admin": 3}

# Every CLI handler is classified exactly once; a test pins the
# partition so a new command cannot silently default to writable.
READ_HANDLERS = frozenset(
    {
        "asset_depreciation",
        "asset_forecast",
        "biosolids_batch",
        "biosolids_cohorts",
        "biosolids_compare",
        "biosolids_decisions",
        "biosolids_limits",
        "biosolids_sample_show",
        "biosolids_samples",
        "biosolids_summary",
        "biosolids_trend",
        "blower_compare",
        "blower_list",
        "blower_observations",
        "blower_setpoint",
        "blower_show",
        "blower_staging",
        "blower_summary",
        "blower_trend",
        "action_list",
        "action_summary",
        "alarm_list",
        "alarm_summary",
        "asset_condition",
        "budget_variance",
        "calibration_adjustments",
        "calibration_catchment",
        "calibration_cohorts",
        "calibration_list",
        "calibration_methods",
        "calibration_overview",
        "calibration_pipe",
        "calibration_worst",
        "asset_list",
        "condition_overview",
        "asset_service_due",
        "asset_show",
        "audit_list",
        "catchment_list",
        "catchment_show",
        "certification_expiring",
        "certification_list",
        "certification_qualified",
        "chemical_list",
        "compliance_check",
        "consent_charge_estimate",
        "consent_charge_summary",
        "consent_charges",
        "consent_compliance",
        "consent_tariff",
        "consent_discharges",
        "consent_limits",
        "consent_list",
        "consent_show",
        "customer_list",
        "dose_opt_compare",
        "dose_opt_fit",
        "dose_opt_recommend",
        "dose_opt_summary",
        "dose_opt_trend",
        "dose_opt_trials",
        "drought_assess",
        "drought_compare",
        "drought_observations",
        "drought_plan_show",
        "drought_plans",
        "drought_stage_history",
        "drought_summary",
        "drought_trend",
        "drought_water_balance",
        "cso_accuracy",
        "cso_assess",
        "cso_forecast_show",
        "cso_forecasts",
        "cso_profile_show",
        "cso_profiles",
        "cso_scenario",
        "cso_summary",
        "cso_watchlist",
        "dosing_check",
        "energy_balance",
        "energy_meter_list",
        "energy_readings",
        "energy_summary",
        "energy_tariffs",
        "flushing_budget",
        "flushing_compare",
        "flushing_due",
        "flushing_effectiveness",
        "flushing_events",
        "flushing_risk",
        "flushing_route_show",
        "flushing_routes",
        "flushing_schedule",
        "flushing_sediment",
        "flushing_summary",
        "flushing_trend",
        "flushing_segments",
        "flow_list",
        "fuel_autonomy",
        "fuel_consumption",
        "fuel_deliveries",
        "fuel_quality",
        "fuel_readings",
        "fuel_reconciliation",
        "fuel_reorder",
        "fuel_summary",
        "fuel_tank_show",
        "fuel_tanks",
        "fuel_trend",
        "fuel_watchlist",
        "flow_summary",
        "flow_wet_days",
        "handover_digest",
        "handover_list",
        "heat_capacity",
        "heat_cold_snap",
        "heat_compare",
        "heat_days",
        "heat_sink_list",
        "heat_source_list",
        "heat_summary",
        "heat_trend",
        "health",
        "hydraulics_catchment",
        "hydraulics_headroom",
        "hydraulics_pipe",
        "loads_report",
        "metrics",
        "incident_list",
        "inspection_condition",
        "inspection_due",
        "inspection_list",
        "collection_follow_up",
        "customer_statement",
        "data_quality",
        "dispatch_compare",
        "dispatch_plan_list",
        "dispatch_plan_show",
        "dispatch_summary",
        "dispatch_unit_list",
        "dispatch_unit_show",
        "dispatch_variance",
        "invoice_aging",
        "invoice_list",
        "invoice_payments",
        "invoice_show",
        "manhole_list",
        "manhole_show",
        "manifest_list",
        "manifest_show",
        "manifest_summary",
        "operator_list",
        "overflow_compliance",
        "overflow_list",
        "overflow_network_compliance",
        "overflow_summary",
        "permit_expiring",
        "permit_forecast_forecast",
        "permit_forecast_scenario",
        "permit_forecast_snapshots",
        "permit_forecast_watchlist",
        "permit_limits",
        "permit_list",
        "permit_statistics",
        "po_late",
        "po_list",
        "po_show",
        "permit_renewals",
        "pipe_list",
        "pipe_show",
        "plant_capacity",
        "plant_list",
        "plant_show",
        "removal",
        "report_digest",
        "report_network",
        "report_overflow_rainfall",
        "report_plant",
        "report_rainfall",
        "report_revenue",
        "rdii_baseline",
        "rdii_events",
        "rdii_list",
        "rdii_rank",
        "rdii_response",
        "rdii_seasonal",
        "rdii_summary",
        "result_list",
        "lab_capacity_analyst_list",
        "lab_capacity_backlog",
        "lab_capacity_compare",
        "lab_capacity_cost_compare",
        "lab_capacity_forecast",
        "lab_capacity_resource_list",
        "lab_capacity_resource_show",
        "lab_capacity_summary",
        "lab_capacity_trend",
        "lab_capacity_utilisation",
        "lab_capacity_what_if",
        "lab_method_budget_show",
        "lab_method_compare",
        "lab_method_list",
        "lab_method_qc_chart",
        "lab_method_review_due",
        "lab_method_show",
        "lab_method_summary",
        "lab_method_trend",
        "reuse_assessments",
        "reuse_compare",
        "reuse_incidents",
        "reuse_recommend",
        "reuse_scheme_list",
        "reuse_scheme_show",
        "reuse_summary",
        "reuse_tier_list",
        "reuse_tier_show",
        "reuse_trend",
        "pump_opt_compare",
        "pump_opt_curve_list",
        "pump_opt_duty_list",
        "pump_opt_runs",
        "pump_opt_station_list",
        "pump_opt_summary",
        "pump_opt_tariff_list",
        "pump_opt_trend",
        "chem_supply_compare",
        "chem_supply_contract_list",
        "chem_supply_cover",
        "chem_supply_delivery_list",
        "chem_supply_dual_check",
        "chem_supply_reliability",
        "chem_supply_reorder",
        "chem_supply_risk",
        "chem_supply_summary",
        "chem_supply_supplier_list",
        "chem_supply_trend",
        "resilience_action_list",
        "resilience_assess_list",
        "resilience_compare",
        "resilience_exposures",
        "resilience_option_list",
        "resilience_plan_list",
        "resilience_plan_show",
        "resilience_summary",
        "resilience_trend",
        "cctv_codes",
        "cctv_compare",
        "cctv_coverage",
        "cctv_defects",
        "cctv_grade",
        "cctv_summary",
        "cctv_survey_list",
        "cctv_survey_show",
        "cctv_trend",
        "valorisation_batch_list",
        "valorisation_batch_show",
        "valorisation_compare",
        "valorisation_dispatches",
        "valorisation_outlet_list",
        "valorisation_outlet_show",
        "valorisation_route_check",
        "valorisation_summary",
        "valorisation_trend",
        "dispersion_compare",
        "dispersion_mitigation_compare",
        "dispersion_mitigations",
        "dispersion_receptor_list",
        "dispersion_receptor_show",
        "dispersion_run_show",
        "dispersion_runs",
        "dispersion_scenario_list",
        "dispersion_scenario_show",
        "dispersion_source_list",
        "dispersion_source_show",
        "dispersion_summary",
        "dispersion_trend",
        "trade_risk_compare",
        "trade_risk_due",
        "trade_risk_history",
        "trade_risk_inspections",
        "trade_risk_list",
        "trade_risk_show",
        "trade_risk_summary",
        "trade_risk_trend",
        "trade_risk_watchlist",
        "role_list",
        "sample_custody_chain",
        "sample_list",
        "sensor_evaluate",
        "sensor_list",
        "telemetry_summary",
        "schedule_due",
        "schedule_list",
        "shift_coverage",
        "shift_list",
        "spc_baselines",
        "spc_capability",
        "spc_chart",
        "sludge_list",
        "sludge_show",
        "sludge_summary",
        "sludge_route_alternatives",
        "sludge_route_outlet_show",
        "sludge_route_outlets",
        "sludge_route_plan_show",
        "sludge_route_plans",
        "sludge_route_quote",
        "sludge_route_schedule",
        "sludge_route_utilisation",
        "sludge_route_variance",
        "wet_weather_accuracy",
        "wet_weather_assess",
        "wet_weather_drawdown",
        "wet_weather_forecast_show",
        "wet_weather_forecasts",
        "wet_weather_profile_show",
        "wet_weather_profiles",
        "wet_weather_summary",
        "wet_weather_trend",
        "wet_weather_watchlist",
        "stock_forecast",
        "stock_forecast_all",
        "stock_list",
        "stock_movements",
        "stock_reorder",
        "storm_list",
        "storm_report",
        "storm_season",
        "storm_show",
        "unit_list",
        "version",
        "asset_cost_history",
        "work_order_cost",
        "work_order_cost_summary",
        "work_order_list",
        "work_order_overdue",
    }
)
SUPERVISOR_HANDLERS = frozenset(
    {
        "backup",
        "biosolids_decide",
        "calibration_adjust",
        "dispatch_plan",
        "dispatch_unit_status",
        "heat_sink_status",
        "heat_source_status",
        "consent_charge_invoice",
        "consent_charge_void",
        "consent_status",
        "consent_tariff_set",
        "export",
        "export_csv",
        "import",
        "invoice_transition",
        "permit_forecast_snapshot_add",
        "permit_renewal_transition",
        "permit_status",
        "plant_status",
        "sludge_route_outlet_status",
        "sludge_route_plan_cancel",
        "sludge_route_plan_confirm",
        "lab_capacity_resource_status",
        "lab_method_review",
        "lab_method_status",
        "reuse_scheme_status",
        "reuse_tier_limit",
        "pump_opt_station_status",
        "chem_supply_contract_status",
        "chem_supply_supplier_status",
        "resilience_option_status",
        "resilience_plan_status",
        "valorisation_outlet_status",
        "dispersion_mitigation_status",
        "dispersion_source_status",
        "wet_weather_profile_set",
        "drought_plan_add",
        "drought_stage_set",
        "cso_profile_add",
    }
)
ADMIN_HANDLERS = frozenset({"restore", "role_remove", "role_set"})


def required_role(handler: str) -> str:
    if handler in READ_HANDLERS:
        return "viewer"
    if handler in SUPERVISOR_HANDLERS:
        return "supervisor"
    if handler in ADMIN_HANDLERS:
        return "admin"
    return "operator"


def role_of(store: Store, actor: str | None) -> str | None:
    if not actor or not actor.strip():
        return None
    row = store.query_one("SELECT role FROM actor_roles WHERE actor = ?", (actor.strip(),))
    return str(row["role"]) if row else None


def enforcement_on(store: Store) -> bool:
    row = store.query_one_required("SELECT COUNT(*) AS n FROM actor_roles")
    return int(row["n"]) > 0


def authorize(store: Store, handler: str, actor: str | None) -> None:
    """Raise a typed permission error when the actor may not run handler."""
    if not enforcement_on(store):
        return
    role = role_of(store, actor)
    needed = required_role(handler)
    if role is None:
        raise DomainError(
            "permission_denied", f"actor {actor!r} has no assigned role; {needed} required"
        )
    if ROLE_RANK[role] < ROLE_RANK[needed]:
        raise DomainError(
            "permission_denied", f"actor {actor!r} is {role}; {needed} required for {handler}"
        )


def authorize_restore_source(source: str | Path, actor: str | None) -> None:
    """Check the actor's role inside a backup being restored to a new path.

    Read-only: the backup file is never migrated or modified. A backup
    with no assigned roles is in bootstrap mode, like a fresh database.
    A backup whose roles cannot be read is refused outright: failing
    open here would let a damaged roles table bypass authorisation.
    """
    path = Path(source)
    if not path.is_file():
        return  # restore_database reports the missing file
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "actor_roles" not in tables:
            return
        rows = conn.execute("SELECT actor, role FROM actor_roles").fetchall()
    except sqlite3.Error as exc:
        raise DomainError(
            "permission_denied", "backup roles could not be verified; restore refused"
        ) from exc
    finally:
        conn.close()
    if not rows:
        return
    roles = {str(name): str(role) for name, role in rows}
    role = roles.get(actor or "")
    needed = required_role("restore")
    if role is None or ROLE_RANK.get(role, -1) < ROLE_RANK[needed]:
        raise DomainError(
            "permission_denied", f"actor {actor!r} may not restore this backup; {needed} required"
        )


def _require_admin(store: Store, actor: str) -> None:
    if enforcement_on(store) and role_of(store, actor) != "admin":
        raise DomainError("permission_denied", f"actor {actor!r} is not an admin")


def set_role(store: Store, actor: str | None, target_actor: str, role: str) -> dict[str, Any]:
    """Assign a role; the first assignment must create an admin."""
    actor = require_actor(actor)
    target = specs.require_text(target_actor, "actor", max_length=200)
    role = specs.require_choice(role, specs.ACTOR_ROLES, "role")
    with store.transaction():
        _require_admin(store, actor)
        if not enforcement_on(store) and role != "admin":
            raise invalid("role", "the first assigned role must be admin")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO actor_roles (actor, role, created_at, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (actor) DO UPDATE SET role = excluded.role,"
            " updated_at = excluded.updated_at",
            (target, role, now, now),
        )
        store.audit(actor, "role_set", "actor", target, role)
    return {"actor": target, "role": role}


def remove_role(store: Store, actor: str | None, target_actor: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_text(target_actor, "actor", max_length=200)
    with store.transaction():
        _require_admin(store, actor)
        existing = role_of(store, target)
        if existing is None:
            raise invalid("actor", f"{target!r} has no assigned role")
        if existing == "admin":
            admins = store.query_one_required(
                "SELECT COUNT(*) AS n FROM actor_roles WHERE role = 'admin'"
            )
            if int(admins["n"]) <= 1:
                raise conflict("cannot remove the last admin")
        store.execute("DELETE FROM actor_roles WHERE actor = ?", (target,))
        store.audit(actor, "role_remove", "actor", target, existing)
    return {"actor": target, "removed_role": existing}


def list_roles(store: Store) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT actor, role, created_at, updated_at FROM actor_roles ORDER BY actor"
    )
