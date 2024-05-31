# Changelog

## Unreleased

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
