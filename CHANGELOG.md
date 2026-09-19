# Changelog

## 0.11.4

- Oversized modules split at their seams with no behaviour
  change, across transfer, trade charging, sludge logistics and
  vehicles, resilience options, rehabilitation schemes and
  benefits, permit percentile modelling, toxicity tests, storm
  compliance, sediment surveys, entity readings, chemical supply,
  receiving reports, nutrient dosing, training reports, lab
  analysts, membrane and grit reports, charging, CCTV defects,
  SPC statistics, trade risk and adjustments, pump energy,
  tankers, hydro-calibration, DBP and carbon planning, fuel
  autonomy, odour scenarios, lining runs, carbon ledger months,
  flow meters, lab method studies, compliance samples, trade
  discharges, outfall inspections, RDII events, toxicity
  programme reports, sludge run delivery, ranking trends and
  energy tariffs. Each split deletes the old code in the same
  commit and updates every caller; no compatibility shims remain.

## 0.11.3

- SQL identifiers in receiving-water inserts and lab SLA breach
  grouping now come from closed allowlists. Oversized modules
  split at their seams with no behaviour change: transfer backup,
  DBP investigations, pump tariffs, hydro-calibration points,
  permit alerts, storm return periods, odour receptors and the
  rehabilitation scoring model each live in their own module.
  An EditorConfig mirrors the enforced formatting, and the
  coverage floor rises to 98.0 after a full-suite measurement
  of 98.08%.

## 0.11.2

- Shared test seeding and scenario helpers in conftest, shared
  list-query shapes for odour, lab and catchment lists, and the
  export-bundle schema split into its own module. No behaviour
  change.

## 0.11.1

- Derived budget actuals now reconcile inside the write
  transaction, so posted differences cannot come from a snapshot
  another writer has moved. Opening a pre-existing database
  tightens it (and its WAL sidecars) to owner-only permissions.
  Edge-case test coverage for the outfall, rehabilitation,
  permit-limit and hydraulic-calibration areas.

## 0.11.0

- Structured logging now renders through structlog processors, with
  the same JSON field set, text format and stderr destination.
  Optional Sentry error tracking: unhandled CLI exceptions are
  reported only when `SETTLEPOINT_SENTRY_DSN` is set, with
  stack-frame variables, source context and user info withheld.
  Import bundles are validated against a declared JSON Schema
  (envelope, format version, table/row/cell shape) before any row is
  applied. Runtime dependencies (structlog, sentry-sdk, jsonschema)
  are pinned exactly in `pyproject.toml` and
  `requirements-runtime.lock`, which CI and the container image now
  install.
- Outfall and diffuser management: outfall register with
  receiving water, diffuser geometry and consent dilution /
  port-availability floors; diffuser port inspections with
  availability and coverage verdicts; plume dilution
  observations against the consent minimum; maintenance
  campaigns with tasks gating completion; tide-window
  discharge scheduling with overlap refusal and measured
  utilisation; compliance, summary, trend, compare, due and
  watchlist reporting.
- Sewer rehabilitation prioritisation depth: recorded candidate
  assessments scoring condition (worse of inspection and CCTV),
  criticality, consequence of failure and hydraulic deficiency
  with stated weights; budget-envelope programme generation in
  score order with deferred and excluded candidates named;
  patch/lining/replacement method-selection records compared on
  whole-life cost; scheme lifecycle from proposed to verified
  with stage gates and post-rehab condition verification; and
  benefit tracking in measured infiltration reduction beside a
  collapses-avoided estimate on stated grade hazards. CSV
  datasets for candidates, schemes and benefits.
- Permit-limit forecasting depth: consent limit-term register
  (percentile, absolute and mean terms with averaging periods,
  effective windows and alert fractions), effluent percentile
  forecasting by log trend plus residual spread, breach-risk
  scoring and headroom reporting per consent, frozen forecast
  runs with threshold alerts, and forecast-versus-actual
  accuracy tracking (bias, MAPE, within-20% rate).
  Schema version 104.
- Network hydraulic model calibration: versioned model register
  per catchment with roughness basis, calibration and held-out
  verification events with observed/modelled flow and depth
  series, Nash-Sutcliffe/RMSE/PBIAS/KGE metrics with stated
  confidence grades, parameter adjustment records with
  before/after values, and recalibration due tracking.
  Schema versions 105-106.

## 0.10.0

- Whole-effluent toxicity testing: species/method programmes with
  stated quality criteria, dilution-series LC50/EC50 and toxic
  units, NOEC/LOEC, compliance against TU limits, retest
  workflow and watchlists.

- Trade-effluent charging depth: strength sampling campaigns with
  aliquot-weighted progress, credit/debit adjustment notes with
  segregated approval, estimated-versus-actual reconciliation,
  charge forecasts, tariff what-if and comparison, arrears ageing
  and customer statements. Storm compliance reporting:
  effective-dated catchment targets, monthly/annual return
  periods with frozen snapshots, preparation checklists,
  segregated sign-off, rainfall-adjusted performance and
  dry-spill investigations.
- Energy and carbon accounting: versioned emission-factor
  registry with stated basis, annual carbon budgets with
  variance tracking, abatement projects with payback and realised
  savings, scope-split reporting and a frozen monthly ledger
  with restatement. Sludge logistics optimisation: storage units
  with days-of-storage forecasts, haul fleet availability, and
  greedy assignment runs under capacity, dry-solids, slot and
  urgent-storage constraints with explicit unassigned tonnage,
  consolidation, backhaul and variance reporting.
- Sewer sediment management: survey campaigns per catchment,
  accumulation-rate estimation between surveys, cleansing
  prioritisation with stated weights, and cleansing work
  packages with before/after verification. Disinfection
  byproduct monitoring: THM/HAA species results per location,
  locational running annual averages against stated limits,
  formation correlation with dose/residual/TOC, and exceedance
  investigations.
- Asset listing is set-based: latest readings are batched per
  source instead of fetched per asset, and network/resources
  command registration is declarative. Sludge route pricing uses
  exact decimal cents; the alarm summary aggregates in SQL.

## 0.9.0

- Pump-station energy optimisation: stations with flow, wet-well
  and starts constraints, duty points with efficiency curves,
  tariff windows, and optimisation runs choosing the cheapest
  feasible duty selection with specific energy and savings.
  Chemical supply resilience: suppliers, primary/alternate
  contracts, delivery reliability, stock cover, reorder points,
  shortage risk and dual-sourcing checks.
- Odour dispersion modelling: emission sources, receptors,
  meteorological scenarios, Gaussian-plume screening runs with
  odour-hour estimates, and mitigation comparison. Trade-effluent
  risk scoring: weighted discharger scores from load variability,
  substances, compliance and spills, with banding, watchlists
  and inspection scheduling.
- Asset resilience and climate adaptation: 5x5 criticality
  scoring, climate hazard exposure, adaptation options priced by
  residual risk, and prioritised resilience plans. Sewer CCTV
  defect coding: internal defect code table, surveys with
  coverage rules, coded observations, segment grading and
  rehabilitation recommendations.
- Laboratory capacity planning: instruments, analysts, skills,
  shifts, demand forecasts, bottleneck and backlog analysis,
  overtime-versus-outsourcing costing and what-if capacity.
  Analytical method validation: validation studies, measurement
  uncertainty budgets, and QC control-chart rules.
- Shared list-query, trend and summary shapes cut near-duplicate
  functions; latest tank rows and governing selections moved to
  SQL window functions. Schema version 86.

## 0.8.0

- Drought and low-flow management: per-catchment plans with
  stage thresholds, dated observations with sediment and odour
  risk, stage history with recovery rules, low-flow assessment
  and water balance. CSO spill forecasting: catchment profiles,
  spill probability and expected volume from rainfall and
  antecedent wetness, frozen forecasts verified against actual
  overflows with Brier scoring, watchlist and storage scenarios.
- Blower and dissolved-oxygen optimisation: blower registry,
  dated DO observations with transfer efficiency and specific
  energy, nitrifier-kinetics DO setpoint and staging analysis.
  Biosolids quality assurance: batch samples judged
  worst-parameter against disposal-route limit tiers, retest
  workflow and release/hold/reject decisions.
- Sewer flushing programmes: routes over pipe segments, sediment
  observations and risk scoring, scheduling and budgeting,
  flush events and effectiveness including repeat-blockage
  change. Standby fuel management: generator fuel tanks,
  readings, deliveries with dipped reconciliation, consumption,
  quality tests, autonomy and resilience watchlist.
- Grit and screenings valorisation: outlet contracts, washed
  batches with grading and mass balance, route acceptance and
  dispatches with diversion reporting. Effluent reuse quality
  tiers: per-use tiers with parameter limits, supply schemes,
  dated assessments, incidents and tier recommendations.
- Declarative CLI parser registration replacing repeated
  register-function bodies; declarations and validation split
  into `specs` and `validation`; governing permit limit selected
  in SQL; cent values derived exactly with Decimal; CSV datasets
  split by area. Schema version 78.

## 0.7.0

- Chemical dosing optimisation: dated dose-response trials, a
  fitted diminishing-returns curve, target-effluent dose
  recommendation with cost per kilogram removed, sensitivity and
  over/under-dose flags. Permit compliance forecasting: limit
  trend regression with headroom, breach date and probability,
  risk-ranked watchlist, load-reduction scenarios and frozen
  forecast snapshots.
- Sludge route planning: outlets with capacity, gate fee, haul
  rate and dry-solids bands; cheapest-feasible weekly plans with
  splitting, scheduling, delivery actuals and variance.
  Wet-weather flow management: plant profiles, runoff and peak
  assessment against pass-forward and storm storage, forecast
  issue/verification, accuracy, readiness watchlist and drawdown
  plans.
- CHP dispatch planning: unit registry with part-load efficiency
  curves, greedy hourly merit-order allocation under minimum
  load/run and start-cost rules, gas balance and plan-versus-
  actual variance. Digester heat recovery: source/sink registries,
  daily heat balance with boiler top-up, effectiveness trend,
  capacity headroom and cold-snap outlook.
- Hydraulic model calibration: modelled-versus-observed flow and
  level per pipe segment, bias/RMSE/tolerance statistics,
  material cohorts and method breakdowns, catchment
  calibrated/stale/uncalibrated status, worst-pipe ranking, and
  audited roughness adjustment acceptance.
- Rainfall-derived inflow and infiltration by catchment: daily
  flow/rainfall series, dry-weather baseline and base
  infiltration, storm-event RDII volume with R-value and response
  lag, seasonal summary, storm-size response curve, and
  rehabilitation ranking. CSV datasets for both areas.
- Schema migrations split into era modules and oversized CLI
  parser/handler modules split at domain seams; shared registry
  creation, status-transition and daily-reading shapes replacing
  repeated module skeletons. Export now covers every schema
  table, including the audit and chemical-movement ledgers;
  list filter columns are validated against the schema allowlist
  and restore authorisation fails closed when backup roles
  cannot be read.

## 0.6.0

- Nutrient removal process control with dated TN/TP/ammonia
  targets, load-weighted summaries and dosing plans; storm-tank
  storage, emptying deadlines and readiness; flow-meter
  calibration, drift projection and corrected totals; membrane
  flux/permeability and fouling forecasts; fats/oils/grease trap
  inspections and servicing; sewer lining delivery with QA-gated
  acceptance; laboratory turnaround service levels with dated
  policies and backlog ageing; sludge-age/SRT wasting control;
  secondary clarifier, tertiary filter, primary settlement and
  sludge thickening performance; operator training records and
  the competency matrix; grit capture and washing quality;
  return-liquor ammonia load balancing; receiving-water quality
  monitoring with dated site limits and upstream/downstream
  impact.
- CSV datasets for the new process areas; shared summary,
  trend, due-list and dataset-builder shapes replacing repeated
  module skeletons; daily-table identifiers now come from the
  schema allowlist and ordering fragments are strictly shaped.

## 0.5.0

- Tanker scheduling against daily capacity and time windows;
  energy/carbon intensity per m3 and per kg BOD removed; consent
  and permit renewal forecasting from measured lead times; pipe
  rehabilitation prioritisation scoring with budget programmes;
  budget actuals auto-fed from energy, chemical, labour, parts and
  sludge ledgers; catchment growth and load forecasting; blower
  aeration optimisation checks; odour complaint management.
- Pump specific-energy and duty balance, sludge landbank nutrient
  loading ceilings, laboratory QA acceptance bands, standby
  generator test compliance, confined-space entry permits, UV dose
  compliance, screenings and septage accounting, infiltration
  estimation, chemical bund inspections, flood defence freeboard,
  legionella flushing, lifting examinations, boundary noise,
  vibration severity zones, fire alarm test rotation, digester gas
  yield and stability, chemical delivery acceptance, and recycled
  water reuse accounting.
- Chlorination CT compliance against a stated temperature/pH
  model, sludge dewatering capture/cake-solids/polymer
  performance, and biogas CHP efficiency against methane energy.
- Importing actor roles now requires an admin once roles exist;
  restore replaces the database atomically; the code-table
  allowlist is derived from the live schema; thin CLI handlers
  are registry entries over shared call factories.

## 0.4.0

- Storm-event reporting with spill/flow impact and season totals;
  trade-effluent consent charging (Mogden-style) invoiced through
  customer billing; statistical process control charts, baselines
  and capability; work-order labour/parts costing.
- Invoice payments with part-payment status, due dates, statements,
  aging buckets and collection follow-up.
- Hydraulic capacity modelling (Manning full-bore, catchment
  bottleneck, plant headroom scenarios), chemical stock forecasting
  from the dosing ledger, and chemical purchase orders with goods
  receipt into stock.
- Alarm lifecycle with escalation and response-time summary;
  Prometheus-format operational metrics; pollutant load mass
  balance; asset condition grading with remaining-life projection;
  shift handover with operational snapshot; permit percentile and
  rolling-mean compliance statistics.
- Overflow spill frequency/duration compliance, data-quality audit
  worklist, corrective actions from incidents, operating budgets
  with variance, and sensor telemetry threshold evaluation.
- Export columns are derived from the live schema; overlapping
  permits no longer double-count compliance results; restore
  authorizes against the backup's roles when the target is new.

## 0.3.0

- Rainfall/infiltration analysis: dry/wet flow split, infiltration
  uplift, rainfall-flow correlation, wet-weather days, and overflow
  events classified by event-day rainfall.
- Trade-effluent consents with strength limits, daily discharge
  recording (over-limit flow recorded and flagged), sampled results
  and compliance reporting.
- Sampling schedules with due/overdue tracking and sample
  chain-of-custody hand-offs with condition flags.
- Asset financials: straight-line depreciation, remaining life and a
  replacement-cost forecast by year.
- Permit renewal workflow (approval extends the permit) and operator
  certifications with expiry and qualified-operator queries.
- Sludge transfer manifests with carrier, dispatch/receipt weights
  and variance reporting.
- Dated energy tariff periods overriding meter base tariffs, and a
  net energy balance with self-sufficiency.
- Flow-proportional dosing targets and daily dosing-vs-flow checks.
- Actor roles and permission enforcement on every command (viewer,
  operator, supervisor, admin), with an honest trust model in
  `docs/security.md`.
- CSV dataset exports (flow, lab results, sludge, energy, overflows)
  written with `0600` permissions.
- Operations digest now surfaces permits expiring without a renewal,
  expiring certifications, sampling schedules due and open sludge
  manifests.
- Internal errors are typed (`internal_error`) instead of bare
  asserts; savepoint identifiers are validated; dead code removed;
  shared filtered-list, as-of and expiring-window query shapes.
- Duplication gate: the filtered metric and repeated-block count now
  ignore formatter fragments of a single logical line (punctuation, a
  lone string literal, a lone name) instead of counting layout as
  duplicated logic. Ceilings are unchanged (filtered 32%, blocks 7)
  and the raw percentage is still reported. Shared CLI test fixtures,
  parser argument helpers, and optional date/datetime range parameters
  remove the underlying repetition.

## 0.2.0

- Sewer network: catchments, manholes with level consistency checks,
  pipe segments with gravity-gradient validation, condition
  inspections with grade-based reinspection dates, and overflow (CSO)
  events with lifecycle, duration and volume reporting.
- Sludge batches with dry-tonnes accounting, disposal routes and cost
  per dry tonne; energy meters and daily readings with exact
  milli-cent tariffs and kWh/m3 intensity reporting.
- Network summary report; operations digest now includes open
  overflows, blocked manholes and inspections due.
- Structured JSON logging to stderr (`--log-level`,
  `SETTLEPOINT_LOG_LEVEL`, `SETTLEPOINT_LOG_FORMAT`) and
  `SETTLEPOINT_DB` database path configuration.
- `health` command verifying integrity, foreign keys and schema
  currency with table counts.
- Container image with pinned build toolchain, non-root user,
  `/data` volume and healthcheck, plus a compose service and
  `.env.example`.
- CLI split into parser, handler and rendering modules; export/import
  coverage for all new entities; coverage floor raised to 93%.

## 0.1.0

- Plants and process units with capacity/bottleneck reporting.
- Equipment assets with status lifecycle and service scheduling.
- Discharge permits, permit limits, samples and lab results, compliance
  evaluation with unassessed-result reporting, removal efficiency.
- Chemical catalogue, per-plant stock, dosing/delivery/adjustment ledger,
  reorder alerts and stock valuation.
- Maintenance work orders and incidents with state machines and overdue
  reporting.
- Operators and shift rostering with overlap, rest and length rules.
- Flow readings with utilisation and period summaries.
- Customers and invoices in exact USD cents with lifecycle transitions.
- Plant report, operations digest, revenue summary, audit trail.
- JSON export/import with partial-import reporting; backup/restore with
  integrity checks.
- Text and JSON CLI with a documented exit-code contract.
