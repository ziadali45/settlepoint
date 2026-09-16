# Architecture

Settlepoint is a single-package Python CLI over one SQLite database.
Runtime dependencies (structlog for structured logging, sentry-sdk for
optional error tracking) are declared in `pyproject.toml` and pinned
with their transitive dependencies in `requirements-runtime.lock`; the
development and build toolchains are pinned in `requirements-dev.lock`
and `requirements-build.lock`.

## Layers

1. **Declarations** (`specs.py`, `validation.py`, `errors.py`) —
   `specs` declares enumerations, limits and parameter units;
   `validation` holds the parsers that turn raw input into checked
   values: codes, dates, exact USD cents, milli-cent energy tariffs.
   `specs` re-exports the validation helpers for existing callers.
   Typed errors carry stable codes. Nothing here touches the database.
2. **Store** (`store.py`, `schema.py`) — append-only migrations in
   `schema` (currently version 106), applied by `store`. The migration
   SQL lives in era modules that `schema` aggregates in version
   order: `schema_foundation` (versions 1-2), `schema_operations`
   (versions 3-10), `schema_control` (versions 11-19),
   `schema_resources` (versions 20-28), `schema_safety`
   (versions 29-36), `schema_process` (versions 37-46),
   `schema_treatment` (versions 47-53), `schema_polishing`
   (versions 54-62), `schema_optimisation` (versions 63-68), and
   `schema_dispatch` (versions 69-70), `schema_flow`
   (versions 71-72), `schema_air` (versions 73-74),
   `schema_network_ops` (versions 75-76: sewer flushing routes,
   sediment observations and flush events; standby fuel tanks,
   readings, deliveries, consumption and quality tests), and
   `schema_reuse` (versions 77-78), `schema_pump_chem`
   (versions 79-80: pump-station energy optimisation; chemical
   supply resilience), `schema_odour_trade`
   (versions 81-82: odour dispersion sources, receptors,
   meteorological scenarios, screening runs and mitigations;
   trade-effluent risk assessments and inspections), and
   `schema_resilience`
   (versions 83-84: asset resilience and climate adaptation; sewer
   CCTV surveys and coded defect observations), and
   `schema_lab_capacity` (versions 85-86: laboratory capacity
   resources, analysts, skills, shifts and recorded days;
   analytical methods, validation studies, uncertainty budgets
   and QC results), `schema_trade_charging` (versions 87-88:
   strength sampling campaigns and samples; charge adjustment
   notes and estimated-versus-actual reconciliations),
   `schema_storm_compliance` (versions 89-90: storm overflow
   targets, return periods and frozen catchment snapshots;
   monitor days, return checks and dry-spill investigations),
   `schema_carbon_accounting` (versions 91-92: emission-factor
   registry, carbon budgets, abatement projects and savings,
   frozen monthly carbon ledger), `schema_sludge_logistics`
   (versions 93-94: sludge storage units and levels, haul
   vehicles and availability; logistics optimisation runs and
   assignments), `schema_sediment_dbp` (versions 95-96:
   sediment survey campaigns, pipe surveys and cleansing
   packages with verification items; DBP sampling locations,
   THM/HAA species results and exceedance investigations), and
   `schema_toxicity` (versions 97-98: whole-effluent toxicity
   programmes and tests; dilution-series rows and the
   repeat/retest workflow), `schema_outfall` (versions
   99-100: outfall register, diffuser port inspections and
   plume dilution observations; maintenance campaigns and
   tasks, tide-window discharge scheduling), `schema_rehab`
   (versions 101-102: rehabilitation candidate assessments and
   budget programmes; schemes, method options, post-rehab
   verifications and benefit records), `schema_permit_forecast`
   (versions 103-104: consent limit terms and frozen percentile
   forecast runs; forecast verifications and threshold alerts),
   and `schema_hydro_cal` (versions 105-106: hydraulic model
   register, calibration/verification events and
   observed/modelled points; parameter adjustments and
   recalibration tasks).
   Transactions (`BEGIN IMMEDIATE`; nested calls
   join the outer transaction), savepoints, the audit trail, and
   closed allowlists for code-keyed tables and readable pragmas.
   Values are always bound parameters; identifiers only come from
   those allowlists.
3. **Domain** — the rules, one module per area:
   - Plants and process units (`plants`), equipment assets (`assets`),
     asset depreciation and replacement forecasting (`asset_life`),
     condition grading and remaining life (`condition`), pump run
     hours and specific-energy efficiency (`pumps`), standby
     generator test compliance (`generators`), vibration
     severity zones (`vibration`).
   - Discharge permits and permit limits (`compliance`); samples, lab
     results, compliance evaluation and removal efficiency
     (`compliance_samples`); sampling schedules and sample
     chain-of-custody (`sampling`), laboratory QA acceptance
     bands (`lab_qa`), pollutant load mass balance
     (`loads`), percentile/rolling compliance statistics
     (`compliance_stats`), permit breach forecasting from lab
     trends (`permit_forecast`, `permit_watchlist`).
   - Chemical catalogue, stock ledger, dosing and reorder alerts
     (`chemicals`), dose-response trial fitting and dosing
     optimisation (`dose_opt`, `dose_reports`), stock forecasting
     from the dosing ledger
     (`forecast`), chemical purchase orders and goods receipt
     (`purchasing`), chemical bund containment inspections
     (`bunds`), chemical delivery acceptance (`deliveries`).
   - Work orders and incidents (`maintenance`), alarm lifecycle and
     escalation (`alarms`), odour complaint hotspots (`odour`),
     corrective actions from incidents
     (`actions`), labour/parts costing
     and estimate variance (`costing`), operators and shift
     rostering with overlap and rest rules (`people`), shift
     handover with operational snapshot (`handover`),
     confined-space entry permits (`confined`), legionella
     flushing control (`legionella`), lifting equipment
     examinations (`lifting`), boundary noise monitoring
     (`noise`), fire alarm test rotation (`fire`).
   - Flow readings, customers and exact-cent invoices (`billing`),
     invoice payments, statements and aging (`payments`),
     operating budgets and variance (`budgets`), ledger-derived
     budget actuals with idempotent posting (`budget_feed`);
     rainfall/infiltration response and wet-weather analysis over the
     same readings (`hydrology`).
   - Sewer network: catchments (`network`), hydraulic capacity
     modelling (`hydraulics`), hydraulic model calibration against
     field observations (`calibration`, reporting in
     `calibration_report`), whole-model hydraulic calibration
     register (`hydro_cal`, calibration/verification events in
     `hydro_cal_events`, points and accept/void in
     `hydro_cal_points`), Nash-Sutcliffe/
     RMSE/bias metrics and confidence grading
     (`hydro_cal_metrics`), parameter adjustments
     (`hydro_cal_adjustments`), recalibration tasks
     (`hydro_cal_recalibrations`), confidence,
     due and watchlist reporting (`hydro_cal_reports`),
     rainfall-derived inflow and
     infiltration by catchment (`rdii`, storm events and
     R-values in `rdii_events`, seasonal/ranking reports
     in `rdii_report`), manholes and pipe segments
     with level/gradient checks (`network_assets`), pipe inspections
     and condition grades (`network_events`), overflow/CSO events
     (`network_overflows`), spill frequency/duration compliance
     (`spill_compliance`), pipe rehabilitation prioritisation
     scoring and budget programmes (`rehab`), catchment growth
     and load forecasting (`growth`), flood defence freeboard
     (`flood`), sewer flushing routes and sediment risk (`flushing`,
     programme scheduling in `flushing_programme`, flush events and
     effectiveness in `flushing_reports`),
     standby fuel tanks and readings (`fuel`, consumption and
     quality in `fuel_resilience`, autonomy and tank entries in
     `fuel_autonomy`, reorder and resilience reporting in
     `fuel_reports`), asset criticality scoring,
     climate hazard exposure (`resilience`, adaptation options in
     `resilience_options`, plans/actions in `resilience_plans`,
     reporting in `resilience_reports`), sewer CCTV surveys (`cctv`,
     coded defect observations and segment grading in
     `cctv_defects`, coverage and reporting in `cctv_reports`).
     Resilience and CCTV commands are
     defined in `cli_parser_resilience` with handlers in
     `cli_handlers_resilience`.
   - Trade-effluent consents and strength limits (`trade`), discharges,
     sampled results and consent compliance (`trade_discharges`),
     strength-based consent charging (`charging`,
     persisted charge lifecycle in `charging_charges`),
     sampling campaigns (`trade_charging`), strength profiles and
     charging summary (`trade_charging_strength`),
     adjustment notes (`trade_adjustments`), estimated-versus-
     actual reconciliations (`trade_reconciliations`),
     forecasts and tariff what-ifs (`trade_charging_forecast`),
     tariff comparisons, trend and watchlist
     (`trade_charging_reports`), arrears ageing and customer
     statements (`trade_charging_arrears`); permit
     renewal workflow (`renewals`), renewal start-by forecasting
     from measured decision lead times (`renewal_forecast`),
     operator certifications (`certifications`).
   - Sludge batches, disposal routes and dry-tonnes accounting
     (`sludge`), sludge transfer manifests (`manifests`), disposal
     outlet pricing and feasibility (`sludge_routes`), weekly
     cheapest-feasible route plans (`sludge_route_plans`), plan
     delivery, variance, schedule and outlet utilisation
     (`sludge_route_delivery`), sludge storage units and levels
     (`sludge_logistics`), the haul fleet (`sludge_vehicles`),
     logistics optimisation runs
     (`sludge_logistics_runs`, run transitions and delivery
     recording in `sludge_run_delivery`, run-planning inputs in
     `sludge_run_planning`, placement engine in
     `sludge_logistics_optimise`, variance/fleet/backhaul reporting in
     `sludge_logistics_reports`, summary/trend/compare/watchlist in
     `sludge_logistics_summary`); energy
     meters, daily readings and kWh/m3 intensity (`energy`, dated
     tariff periods and net energy balance in `energy_tariffs`);
     tanker register and fleet summary (`tankers`), tanker job
     scheduling against daily capacity and time windows
     (`tanker_jobs`), sludge landbank nutrient loading (`landbank`),
     screenings and grit disposal (`screenings`), septage
     receiving (`septage`).
   - Flow-proportional dosing control checks (`dosing`); storm-event
     recording and post-event overflow/flow reporting (`storm`);
     statistical process control charts and baselines (`spc`, pure
     statistics in `spc_stats`),
     sensor telemetry thresholds (`telemetry`), energy/carbon
     intensity per m3 and per kg BOD removed (`carbon`), blower
     and aeration optimisation checks (`aeration`), UV dose
     compliance (`uv`), infiltration and inflow estimation
     (`infiltration`), digester gas yield and stability
     (`digester`), recycled water reuse accounting (`recycled`),
     chlorination CT compliance (`chlorination`), sludge
     dewatering capture and polymer (`dewatering`), biogas CHP
     efficiency (`chp`), nutrient removal process control with
     dated effluent targets, alkalinity accounting and dosing
     estimates (`nutrients`, dosing plan and cold-weather
     outlook in `nutrient_dosing`), storm-tank storage with level
     accounting, emptying deadlines and readiness (`storm_tanks`),
     flow-meter calibration (`flow_meters`, drift and
     correction reporting in `flow_meter_reports`),
     membrane flux, permeability and fouling (`membrane`,
     reporting in `membrane_reports`),
     fats/oils/grease traps, inspections and servicing (`fog`),
     sewer lining projects and delivery summaries (`lining`),
     runs and QA-gated acceptance (`lining_runs`),
     laboratory sample turnaround service levels with dated
     policies, snapshotted due times, backlog ageing and
     breach-risk forecasting (`lab_sla`, reporting in
     `lab_sla_reports`), sludge age, MLSS
     inventory and wasting control (`sludge_age`), secondary
     clarifier loading and blanket control (`clarifier`),
     tertiary filtration and backwash control (`filters`),
     primary settlement capture and withdrawal (`primary`),
     sludge thickening capture and polymer use (`thickening`),
     operator training records, pass expiry from course validity
     and the competency matrix (`training`, reporting in
     `training_reports`), grit
     channel/classifier/washer capture and washing quality
     (`grit`, summary/trend/compare/capacity reporting in
     `grit_reports`), return liquor ammonia load and balancing
     (`return_liquors`), receiving-water quality monitoring with
     dated site limits, exceedance verdicts and
     upstream/downstream impact (`receiving`, reporting in
     `receiving_reports`), wet-weather plant
     profiles, storm assessment and forecast verification
     (`wet_weather`), forecast accuracy, readiness watchlist,
     drawdown plans and plant summary (`wet_weather_reports`),
     CHP unit registry with part-load efficiency curves
     (`dispatch`), greedy hourly biogas allocation in merit order
     with minimum load/run and start-cost rules
     (`dispatch_engine`), dispatch plan storage and retrieval
     (`dispatch_plan`), plan-versus-actual variance and dispatch
     summaries (`dispatch_outcomes`), digester heat sources, sinks
     and daily heat balance (`heat_recovery`), heat-recovery
     summaries, effectiveness trend, plant comparison, capacity
     headroom and cold-snap outlook (`heat_outlook`), drought
     low-flow plans, stage history and flushing risk (`drought`),
     drought assessment and water balance (`drought_reports`),
     CSO spill-risk profiles and frozen forecasts (`cso`), CSO
     watchlist, scenarios and verification accuracy
     (`cso_reports`), blower registry and dated DO observations
     with transfer-efficiency and specific-energy verdicts
     (`blower_opt`), DO setpoint and staging analysis
     (`blower_reports`), aeration summaries and plant ranking
     (`blower_summary`), biosolids QA samples judged
     worst-parameter against disposal-route limits
     (`biosolids_qa`), batch release decisions and QA standing
     (`biosolids_reports`), QA summaries, route cohorts and plant
     ranking (`biosolids_summary`), washed grit and screenings
     valorisation with grading, route acceptance criteria and
     mass balance (`valorisation`, `valorisation_batches`,
     reporting in `valorisation_reports`), effluent reuse
     quality tiers and supply schemes (`reuse_tiers`, assessments
     in `reuse_quality`, incidents in `reuse_incidents`,
     reporting in `reuse_reports`), pump-station energy
     optimisation (`pump_energy`, efficiency curves and the
     selection model in `pump_energy_curves`, tariff windows in
     `pump_tariffs`, runs in `pump_optimisation`, reporting in
     `pump_energy_reports`), chemical supply
     resilience (`chem_supply`, deliveries and supplier
     reliability in `chem_supply_deliveries`, cover/reorder in
     `chem_supply_risk`, dual-sourcing/shortage risk in
     `chem_supply_shortage`, reporting in `chem_supply_reports`),
     odour dispersion screening
     with a Gaussian plume over sources, receptors and weather
     scenarios (`odour_dispersion` for the plume model and
     sources, scenarios and runs in `odour_scenarios`, receptors
     in `odour_receptors`, mitigations in `odour_mitigations`,
     reporting in `odour_reports`), and
     trade-effluent discharger risk scoring from load
     variability, substances, compliance and spills
     (`trade_risk`, inspections in `trade_risk_inspections`,
     reporting in `trade_risk_reports`),
     laboratory capacity
     resources and capacity days (`lab_capacity`, analysts,
     skills and shifts in `lab_analysts`,
     forecast/utilisation in `lab_capacity_plan`, costing in
     `lab_capacity_cost`),
     analytical method register (`lab_methods`, validation
     studies and review clock in `lab_method_studies`,
     uncertainty budgets and QC control charts in
     `lab_uncertainty`, reporting in `lab_method_reports`),
     storm overflow compliance returns with effective-dated
     catchment targets, monitor days and frozen snapshots
     (`storm_compliance`, return periods in `storm_periods`,
     preparation checklist, sign-off and submission in
     `storm_compliance_workflow`, dry-spill cases
     in `storm_investigations`, reporting in
     `storm_compliance_reports`, trends and comparisons in
     `storm_compliance_trends`), carbon accounting depth:
     versioned emission factors (`carbon_factors`), annual
     budgets and realised savings (`carbon_planning`), abatement
     projects (`carbon_projects`),
     scope-split measurement (`carbon_ledger`), the frozen
     monthly ledger (`carbon_ledger_months`), variance,
     comparison and watchlist
     reporting (`carbon_reports`), sewer sediment survey
     campaigns, accumulation rates and weighted cleansing
     prioritisation (`sediment_mgmt`, surveys in
     `sediment_surveys`, cleansing packages with
     before/after verification in `cleansing_packages`), and
     disinfection byproduct species results (`dbp`), locational
     running annual averages and formation correlation
     (`dbp_reports`), and exceedance investigations
     (`dbp_investigations`), with summary/trend/compare/watchlist
     reporting for both in `sediment_dbp_reports`, and
     whole-effluent toxicity programmes (`toxicity`), tests and
     dilution series (`toxicity_tests`), LC50/EC50 interpolation, NOEC/LOEC
     significance, toxic-unit limits and quality invalidation
     (`toxicity_evaluation`), the repeat/retest workflow
     (`toxicity_retests`), summary/trend/compare and filtered
     exceedance/invalid reporting (`toxicity_reports`), and
     programme compliance/history/due/watchlist reporting
     (`toxicity_programme_reports`); outfall register
     (`outfall`), diffuser port inspections
     (`outfall_inspections`), plume dilution
     observations (`outfall_plume`), maintenance campaigns and
     tasks (`outfall_campaigns`), tide-window discharge
     scheduling (`outfall_tide`), and compliance/summary/trend/
     due/watchlist reporting (`outfall_reports`); sewer
     rehabilitation candidate scoring from condition,
     criticality, consequence and hydraulic deficiency
     (`rehab_candidates`, assessment model in
     `rehab_candidate_assessment`, scoring model in
     `rehab_scoring`),
     budget-envelope programme generation
     (`rehab_programmes`), scheme lifecycle (`rehab_schemes`)
     with method options in `rehab_scheme_options`, and
     post-rehab verification with
     infiltration and collapses-avoided benefit tracking
     (`rehab_benefits`, reporting in `rehab_benefit_reports`);
     the consent limit-term register
     (`permit_terms`), log-trend percentile forecasting with
     breach-risk bands (`permit_percentile`, pure statistical
     model in `permit_percentile_model`), and
     forecast-versus-actual accuracy (`permit_accuracy`),
     headroom, risk-register and horizon reporting
     (`permit_accuracy_reports`, threshold alerts in
     `permit_alerts`).
     Shared summary and plant-ranking shapes for the
     daily-reading modules live in `ranking`, so league-table
     rules (unmeasured plants last, stable ties) are defined
     once, and the monthly-trend payloads built on them live in
     `ranking_trends`; asset-registry listing shapes
     (batched latest-reading dressing, hydraulic capacity, due
     lists) live in `entity_shapes`, so listing a registry costs
     one query per latest-row source, not one per asset; the
     shared list-query shapes
     (optional code/plant/status filters, date windows, verdict
     merging around each module's own SQL literal) live in
     `queries`; the shared registry-creation
     sequence (plant check, duplicate refusal, stamped insert,
     audit) lives in `entities`, and the shared daily-reading
     recording sequence (refused-status and duplicate-day guards,
     stamped insert, audit, verdict fields) lives in
     `entity_readings`.
   - Actor roles and write permissions (`permissions`, handler
     classification tables in `permissions_handlers` and
     `permissions_handlers_programmes`).
   - Cross-entity reports and the operations digest (`reports`),
     JSON export/import (`transfer`, import in `transfer_import`,
     bundle schema in `transfer_schema`, backup/restore in
     `transfer_backup`),
     CSV dataset
     exports (`csv_export`, datasets in `csv_datasets_process`,
     `csv_datasets_network`, `csv_datasets_operations`,
     `csv_datasets_resilience`, `csv_datasets_trade_charging`,
     `csv_datasets_storm_compliance`, `csv_datasets_carbon_accounting`,
     `csv_datasets_sludge_logistics`, `csv_datasets_sediment_dbp`,
     `csv_datasets_toxicity`, `csv_datasets_outfall`,
     `csv_datasets_rehab`, `csv_datasets_permit_limit` and
     `csv_datasets_hydro_cal`),
     database health (`health`),
     Prometheus-format operational metrics (`metrics`),
     data-quality audit worklist (`data_quality`).
   Aggregations are set-based SQL, not whole-table loads.
4. **CLI** — argument definitions (`cli_parser`, `cli_parser_ops`,
   declarative group tables registered through `cli_parser_spec`,
   `cli_parser_network`, `cli_parser_resources`,
   `cli_parser_logistics`, `cli_parser_admin`,
   `cli_parser_analytics`, `cli_parser_process`,
   `cli_parser_treatment`, `cli_parser_solids`,
   `cli_parser_compliance`, `cli_parser_chemicals`,
   `cli_parser_alerts`, `cli_parser_billing`,
   `cli_parser_safety`, `cli_parser_energy`, `cli_parser_dose`,
   `cli_parser_hydro`, `cli_parser_sludge_routes`,
   `cli_parser_energy_plan`, `cli_parser_flow`,
   `cli_parser_air`, `cli_parser_network_ops`,
   `cli_parser_reuse`, `cli_parser_pump_chem`,
   `cli_parser_odour_trade`, `cli_parser_resilience`,
   `cli_parser_lab`, `cli_parser_trade_charging`,
   `cli_parser_storm_compliance`, `cli_parser_carbon_accounting`,
   `cli_parser_sludge_logistics`, `cli_parser_sediment_dbp`,
   `cli_parser_toxicity`, `cli_parser_outfall`,
   `cli_parser_rehab`, `cli_parser_permit_limit`,
   `cli_parser_hydro_cal`),
   thin handlers (`cli_handlers_ops`, `cli_handlers_network`,
   `cli_handlers_resources`, `cli_handlers_admin`,
   `cli_handlers_analytics`, `cli_handlers_process`,
   `cli_handlers_treatment`, `cli_handlers_solids`,
   `cli_handlers_compliance`, `cli_handlers_chemicals`,
   `cli_handlers_billing`, `cli_handlers_safety`,
   `cli_handlers_energy`, `cli_handlers_waste_streams`,
   `cli_handlers_dose`, `cli_handlers_hydro`,
   `cli_handlers_sludge_routes`, `cli_handlers_energy_plan`,
   `cli_handlers_flow`, `cli_handlers_air`,
   `cli_handlers_network_ops`, `cli_handlers_reuse`,
   `cli_handlers_pump_chem`, `cli_handlers_odour_trade`,
   `cli_handlers_resilience`, `cli_handlers_lab`,
   `cli_handlers_trade_charging`, `cli_handlers_storm_compliance`,
   `cli_handlers_carbon_accounting`, `cli_handlers_sludge_logistics`,
   `cli_handlers_sediment_dbp`, `cli_handlers_toxicity`,
   `cli_handlers_outfall`, `cli_handlers_rehab`,
   `cli_handlers_permit_limit`, `cli_handlers_hydro_cal`,
   shared types in
   `cli_support`) that unpack arguments, call one domain function and
   decide the exit code, text rendering (`cli_render`), and the entry
   point (`cli`) that resolves
   environment configuration once and dispatches. Renderers format
   only; derivations live in the domain layer.
5. **Logging and error tracking** (`logging_setup`, `error_tracking`)
   — structured JSON logs to stderr (never stdout, so `--json` stays
   one clean document), rendered through structlog processors and
   configured from `--log-level` / `SETTLEPOINT_LOG_LEVEL` and
   `SETTLEPOINT_LOG_FORMAT`. Error tracking is off unless
   `SETTLEPOINT_SENTRY_DSN` is set, in which case unhandled CLI
   exceptions are reported to Sentry with restricted data collection.
   The domain layer never reads the environment itself.

## Data model

Plants own process units, assets, permits, samples, stock, work
orders, incidents, shifts, flow readings, catchments, sludge batches
and energy meters. Permit limits are per parameter and averaging
period; lab results are checked against the limits of permits active
on the sampling date, and results with no matching limit are reported
as unassessed rather than compliant. Chemical movements are an
append-only ledger behind the stock balance. Invoices store exact
integer cents; line amounts round half-up from quantity × unit price.

Catchments drain to one plant. Manholes record cover and invert
levels that must agree with their depth; pipe segments connect two
manholes in the same catchment and must fall downstream for gravity
flow — flat pipes (gradient under 0.2%) are flagged, not refused.
Inspections grade condition 1–5 and set the next due date by grade.
Overflow events stay open until contained and close only with an end
time, so duration and estimated volume are always reportable.

Sludge batches are tracked in wet tonnes and dry-solids percentage;
dry tonnes drive disposal cost reporting. Energy meters measure one
kind in its natural unit at a milli-cent tariff; reading costs round
half-up to whole cents, and the energy summary reports electricity
intensity (kWh per m3 treated), flagged partial when flow days are
missing.

## Transactions and audit

Every multi-row write runs in one transaction, and check-then-write
rules re-read inside the write lock. Imports run in one transaction
with a savepoint per row, so bad rows are reported while good rows
land. Every mutation requires a non-blank actor and writes an audit
row in the same transaction.

## Health and deployment

`settlepoint health` verifies SQLite integrity, foreign-key
consistency and schema currency, and reports table row counts; it
exits 1 when degraded. The container image (`Dockerfile`) builds the
wheel with the pinned build toolchain, installs the pinned runtime
dependencies from `requirements-runtime.lock`, runs as a non-root
user with
the database on a `/data` volume, and uses `health` as its
HEALTHCHECK. `docker-compose.yml` wires the same image to a named
volume; `.env.example` documents the environment variables,
including the optional Sentry DSN.

## Exit codes

`0` answered, `1` negative or partial answer, `2` unusable input or
environment. Partial answers are never reported as success.
