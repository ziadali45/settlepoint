# Command reference

Global options come before the command:

```bash
settlepoint --db PATH --actor NAME [--json] <command> ...
```

- `--db` — SQLite database path (default `$SETTLEPOINT_DB` or
  `settlepoint.db`), created `0600`.
- `--actor` — required for every mutation; recorded in the audit trail.
- `--json` — emit one JSON document instead of text.
- `--help` — show help for the parser or any command and exit.
- `--log-level` — `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`
  (default `$SETTLEPOINT_LOG_LEVEL` or `WARNING`). Logs are structured
  JSON on stderr (`SETTLEPOINT_LOG_FORMAT=text` for plain text) and
  never pollute stdout. Unhandled exceptions are reported to Sentry
  only when `SETTLEPOINT_SENTRY_DSN` is set. See `.env.example` for
  all environment variables.

Exit codes: `0` answered, `1` negative or partial answer (permit
violations, overdue work, reorder alerts, partial import, missing flow
days, unrostered coverage, degraded health, open overflows, inspections
due, partial energy summary), `2` unusable input or environment. Errors
carry a stable code (`invalid_input`, `not_found`, `duplicate`,
`conflict`, `invalid_transition`, `insufficient_stock`,
`actor_required`, `internal_error`).

## Commands

Setup and data movement: `init`, `version`, `health`, `metrics`
(operational gauges; `--format prometheus` for text exposition),
`data-quality` (audit worklist; exit 1 with issues), `export`,
`export-csv` (datasets: flow, lab_results, sludge, energy, overflows,
nutrients, sludge_age, clarifiers, filters, primary, thickeners,
grit, lab_sla, return_liquors, membrane, storm_events,
flow_meter_checks, fog_services, lining, chlorination,
dewatering, chp, digester, recycled, dose_trials,
permit_forecast_snapshots, calibration, rdii, sludge_allocations,
wet_weather_forecasts, dispatch, heat, drought_observations,
cso_forecasts, blower_observations, biosolids_qa, flush_events,
fuel_deliveries, fuel_readings, valorisation_dispatches,
reuse_assessments, pump_optimisation_runs, chem_supply_deliveries,
dispersion_runs, trade_risk_assessments, resilience_assessments,
cctv_defects, lab_capacity_days, lab_validation_studies,
lab_qc_results, charge_strength_samples, charge_adjustments,
charge_reconciliations, storm_return_snapshots, storm_monitor_days,
storm_investigations, carbon_ledger, carbon_ledger_lines,
abatement_savings, sludge_storage_levels, sludge_logistics_assignments,
sediment_surveys, cleansing_package_items, dbp_results,
dbp_investigations, toxicity_tests, toxicity_dilutions,
toxicity_retests, diffuser_inspections, plume_observations,
tide_discharge_windows, rehab_candidates, rehab_schemes,
rehab_benefits, permit_limit_terms, permit_percentile_runs,
permit_forecast_alerts, hydro_cal_models, hydro_cal_events,
hydro_cal_points, hydro_cal_adjustments,
hydro_cal_recalibrations; optional
`--plant`/`--since`/`--until` filters),
`import`, `backup`,
`restore`, `audit`. Roles: `role set`, `role list`, `role remove`
(assigning the first admin turns permission enforcement on; see
`docs/security.md`).

Plants and process units: `plant add`, `plant list`, `plant show`,
`plant status`, `plant capacity`, `unit add`, `unit list`, `unit status`.

Sewer network: `catchment add`, `catchment list`, `catchment show`,
`catchment status`, `catchment forecast` (population, DWF and BOD
load trajectory; exit 1 when a capacity ceiling is reached inside
the horizon), `catchment scenarios` (low/central/high growth),
`catchment plant-forecast` (all catchments of a plant against
design flow), `manhole add`, `manhole list`, `manhole show`,
`manhole status`, `pipe add`, `pipe list`, `pipe show`, `pipe status`,
`pipe rehab-ranking` (weighted condition/age/material/diameter/
overflow score with components exposed; exit 1 with critical or
uninspected pipes), `pipe rehab-programme` (highest priority first
within `--budget`, deferrals named),
`inspection add`, `inspection list`, `inspection due`,
`inspection condition`, `overflow add`, `overflow list`,
`overflow transition`, `overflow summary`, `overflow compliance`,
`flood add`, `flood list`, `flood inspect`, `flood summary`
(freeboard against design flood level; exit 1 with at-risk
defences)
(spill frequency/duration assessment; exit 1 unless green),
`overflow network-compliance`.

Assets: `asset add`, `asset list`, `asset show`, `asset status`,
`asset service`, `asset service-due`, `asset financials` (purchase
cost, useful life, residual and replacement cost in USD),
`asset depreciation` (book value and remaining life; exit 1 past end
of life), `asset forecast` (replacement cost by year; exit 1 when
replacements are already overdue), `asset assess` (condition grade
1-5; exit 1 at grade 4+), `asset condition` (grade trend and
remaining life to intervention), `asset condition-overview`,
`asset pump-record` (daily run hours, starts, volume, energy),
`asset pump-runs`, `asset pump-efficiency` (kWh per megalitre,
short-cycling flags; exit 1 when a pump short-cycles),
`asset duty-balance` (run-hour sharing; exit 1 when unbalanced),
`asset generator-test` (standby load test; exit 1 unless started,
transferred and at least 30% load), `asset generator-tests`,
`asset generator-compliance` (successful test within 35 days and
fuel autonomy; exit 1 when a set is non-compliant),
`asset vibration-record` (severity zone; exit 1 when
unsatisfactory or worse), `asset vibration-readings`,
`asset vibration-summary` (zone, trend and hot bearings per
asset; exit 1 on concern).

Permits and laboratory: `permit add`, `permit list`, `permit status`,
`permit limit-add`, `permit limits`, `permit renewal-add`,
`permit renewals`, `permit renewal-transition` (approval extends the
permit expiry), `permit expiring` (exit 1 when a permit has no open
renewal), `permit renewal-forecast` (start-by dates for permits and
trade consents from measured decision lead time; exit 1 when a
renewal is already overdue to start), `permit renewal-worklist`
(start-by dates inside `--within-days`; exit 1 when any has not
started), `permit statistics` (percentile and rolling-mean
compliance; exit 1 on breach), `sample add`, `sample list`,
`sample result-add`, `sample results`, `sample custody` (record a
chain-of-custody hand-off; exit 1 on a damaged/leaking condition),
`sample custody-chain`, `sample qa-add` (duplicate/spike/blank/
standard; exit 1 on a failed check), `sample qa-list`,
`sample qa-summary` (pass rates; exit 1 with failures),
`compliance`, `removal`.

Sampling schedules: `schedule add`, `schedule list`, `schedule due`
(exit 1 when any schedule is due), `schedule complete` (exit 1 when
the sample was taken late), `schedule deactivate`, `schedule activate`.

Chemicals and stock: `chemical add`, `chemical list`,
`chemical bund-inspect` (110% containment rule; exit 1 on a failed
inspection), `chemical bund-inspections`, `chemical bund-summary`
(exit 1 with failed or overdue bunds),
`chemical delivery-record` (concentration against specification;
rejected loads never reach stock; exit 1 on rejection),
`chemical deliveries`, `chemical delivery-summary` (supplier
rejection rates; exit 1 with rejections), `stock receive`,
`stock dose`, `stock adjust`, `stock list`, `stock reorder`,
`stock movements`, `stock dosing-target` (flow-proportional target in
mg/L), `stock dosing-check` (exit 1 on breach or unassessed days),
`stock forecast` (days of cover and order quantity from the dosing
ledger; exit 1 when reorder is due or unforecastable),
`stock forecast-all`.

Alarms: `alarm raise` (exit 1 for high/critical), `alarm list`
(exit 1 while any alarm is active), `alarm acknowledge`,
`alarm shelve`, `alarm clear`, `alarm summary` (exit 1 when an
unacknowledged alarm has passed its escalation age).

Odour: `odour add` (intensity 1-5, suspected source, wind
direction), `odour list`, `odour transition` (resolution requires
`--resolution`), `odour summary` (hotspots by source and wind,
repeat complainants, response times; exit 1 with open complaints).

Sludge: `sludge add`, `sludge list`, `sludge show`, `sludge transition`,
`sludge summary`. Transfer manifests: `manifest add`, `manifest list`,
`manifest show`, `manifest transition`, `manifest summary` (exit 1
when delivered weight varies from dispatched by more than 5%).

Energy: `energy meter-add`, `energy meter-list`, `energy record`,
`energy readings`, `energy summary`, `energy tariff-add` (dated tariff
period overriding the meter base tariff), `energy tariffs`,
`energy balance` (grid import versus on-site generation).

Trade effluent: `consent add`, `consent list`, `consent show`,
`consent status`, `consent limit-add`, `consent limits`,
`consent discharge` (exit 1 when over the consented daily flow),
`consent discharges`, `consent result-add`, `consent compliance`
(exit 1 on flow/strength violations or unassessed results).
Charging: `consent tariff-set` (fixed/volume/BOD/SS elements in USD,
reference strengths, exceedance surcharge), `consent tariff`,
`consent charge-estimate` (exit 1 when strength was assumed or flow
exceeded), `consent charge-create`, `consent charges`,
`consent charge-invoice`, `consent charge-void`,
`consent charge-summary`.

Purchasing: `purchase-order create` (lines as
`CHEMICAL|quantity|unit-cost-usd`), `purchase-order list`,
`purchase-order show`, `purchase-order transition`,
`purchase-order receive` (goods receipt into stock),
`purchase-order late` (exit 1 when orders are overdue).

Maintenance and incidents: `work-order add`, `work-order list`,
`work-order transition`, `work-order overdue`, `incident add`,
`incident list`, `incident transition`. Costing: `work-order estimate`,
`work-order labour-add`, `work-order part-add`, `work-order cost`
(exit 1 over estimate or unreconciled), `work-order cost-summary`,
`work-order asset-cost`.

People: `operator add`, `operator list`, `operator activate`,
`operator deactivate`, `shift add`, `shift list`, `shift coverage`.
Certifications: `certification add`, `certification list`,
`certification expiring` (exit 1 when any expire within the window),
`certification qualified` (exit 1 when nobody is qualified).

Flow and billing: `flow record`, `flow list`, `flow summary`,
`flow wet-days`, `customer add`, `customer list`, `invoice create`
(optional `--due-on`; issuing defaults to period end + 30 days),
`invoice list`, `invoice show`, `invoice transition`,
`invoice pay` (part-payments move the invoice to `part_paid`),
`invoice payments`, `invoice statement` (exit 1 with money
outstanding), `invoice aging` (exit 1 when anything is overdue),
`invoice follow-up`.

Shift handover: `handover create` (snapshots active alarms, open
work and incidents; exit 1 with active alarms), `handover list`,
`handover acknowledge`, `handover digest` (exit 1 while any
handover is unacknowledged).

Corrective actions: `action create`, `action list`,
`action transition` (completion requires `--evidence`),
`action summary` (exit 1 with overdue actions).

Confined space: `entry issue` (refused on an unsafe atmosphere,
missing attendant or rescue plan, or validity over 12 hours),
`entry list`, `entry close`, `entry board` (live entries and
expired-unclosed permits; exit 1 when any expired unclosed).

Legionella: `legionella outlet-add`, `legionella outlets`,
`legionella flush` (exit 1 when the temperature is in the growth
range), `legionella summary` (exit 1 with overdue or growth-range
outlets).

Lifting: `lifting add`, `lifting list`, `lifting examine` (a fail
quarantines the item; exit 1 on fail), `lifting summary` (exit 1
with equipment unfit for use).

Noise: `noise record` (exit 1 above the period limit),
`noise list`, `noise summary` (exceedances by period, plant
contribution after background subtraction; exit 1 on exceedance).

Fire: `fire call-point-add`, `fire call-points`, `fire test`
(exit 1 on fail or sounder failure), `fire summary` (rotation
coverage and weekly test gap; exit 1 on overdue or failed
points).

Budgets: `budget set`, `budget actual` (negative amounts are
credits), `budget variance` (exit 1 on overspend or unbudgeted
spend), `budget derived` (actuals derived from energy, dosing,
work-order and sludge ledgers), `budget reconcile` (derived versus
recorded; exit 1 while anything is unrecorded),
`budget post-derived` (posts the derived figures; re-running posts
only the difference).

Hydraulics: `hydraulics pipe` (Manning full-bore capacity; exit 1
when flat or below self-cleansing velocity), `hydraulics catchment`
(bottleneck versus peak dry-weather flow), `hydraulics headroom`
(growth scenarios against effective plant capacity).

Hydraulic calibration: `calibration record` (modelled versus
observed flow and level for one pipe; exit 1 outside 10%
tolerance), `calibration list`, `calibration pipe` (bias, RMSE,
within-tolerance share and suggested roughness factor; exit 1
unless the verdict is keep roughness), `calibration cohorts`
(error pooled by pipe material), `calibration catchment`
(calibrated/stale/uncalibrated by coverage, recency and RMSE;
exit 1 unless calibrated), `calibration worst` (pipes ranked by
RMSE), `calibration overview` (every catchment, worst first),
`calibration adjust` (accept a roughness factor, supervisor;
needs three observations), `calibration adjustments`,
`calibration methods` (error split by observation method).

Network hydraulic model calibration: `hydro-cal model-add`
(versioned model build per catchment with roughness basis,
infiltration and runoff coefficient), `hydro-cal model-list`,
`hydro-cal model-show`, `hydro-cal model-status` (supervisor;
activating supersedes the catchment's current model),
`hydro-cal event-add` (calibration or verification event at a
monitor; kind fixed at recording), `hydro-cal event-list`,
`hydro-cal event-show`, `hydro-cal event-accept` (supervisor;
freezes the point series, needs three good points),
`hydro-cal event-void` (supervisor, stated reason),
`hydro-cal point-add` (observed/modelled flow and optional
depth pair), `hydro-cal point-list`, `hydro-cal evaluate`
(Nash-Sutcliffe, RMSE, PBIAS, KGE and confidence grade; exit 1
on grade D/E/ungraded), `hydro-cal adjustment-add` (parameter
before/after; verification events cannot justify tuning),
`hydro-cal adjustment-list`, `hydro-cal adjustment-show`,
`hydro-cal adjustment-status` (supervisor; applying a
catchment-scope change updates the register),
`hydro-cal recalibration-add`, `hydro-cal recalibration-list`,
`hydro-cal recalibration-show`, `hydro-cal recalibration-status`
(supervisor; completion needs an accepted calibration event),
`hydro-cal confidence` (calibration vs verification grade and
recalibration clock), `hydro-cal catchment-confidence`,
`hydro-cal monitors` (fit split by monitor), `hydro-cal due`,
`hydro-cal watchlist`, `hydro-cal summary`, `hydro-cal compare`.

RDII: `rdii record` (catchment daily flow and rainfall),
`rdii list` (daily excess over the dry-weather baseline),
`rdii baseline` (median dry-day flow, base infiltration against
the population estimate; exit 1 when partial), `rdii events`
(storm events with RDII volume, R-value and response lag),
`rdii summary` (overall R-value and rehabilitation priority;
exit 1 when flagged or partial), `rdii seasonal` (seasonal
rainfall, excess and R-value), `rdii rank` (catchments ranked by
R-value with rehabilitation candidates), `rdii response`
(R-value by storm size band).

Telemetry: `sensor add`, `sensor list`, `sensor record` (exit 1 on
threshold breach), `sensor evaluate`, `sensor summary` (exit 1 with
breaching or stale sensors).

Loads: `loads report` (influent/effluent mass balance in kg/day,
removal by mass, population equivalent for BOD; exit 1 when either
side has no flow-paired samples).

Aeration: `aeration check` (dissolved-oxygen lanes against a target
band, estimated energy waste from over-aeration with the model
stated in the output; exit 1 with recommendations or missing data).

UV disinfection: `uv record`, `uv readings`, `uv summary` (dose
against target and UVT against design minimum, with failure
causes; exit 1 on a failing day).

Infiltration: `infiltration report` (median dry-day flow against
population dry weather flow, rainfall response per mm; exit 1 on
high response or missing data), `infiltration compare`.

Digester: `digester record` (exit 1 on an unstable reading),
`digester readings`, `digester summary` (specific gas yield,
methane energy, unstable days; exit 1 with unstable days),
`digester trend` (monthly specific gas yield).

Recycled water: `recycled record` (uses may not exceed
production), `recycled days`, `recycled summary` (reuse rate and
share of treated flow), `recycled trend` (monthly reuse rate),
`recycled compare` (rank plants by reuse rate).

Chlorination: `chlorination record` (exit 1 when CT is below the
temperature/pH-adjusted requirement or dechlorinated residual is
high), `chlorination readings`, `chlorination summary` (CT
compliance, chlorine use, shortfall days), `chlorination trend`
(monthly compliance), `chlorination compare` (rank plants by CT
compliance).

Dewatering: `dewatering record` (exit 1 on low capture, excess
polymer or wet cake), `dewatering runs`, `dewatering summary`
(feed-weighted capture, cake solids and polymer rate),
`dewatering trend` (monthly capture), `dewatering compare` (rank
plants by capture).

CHP: `chp record` (output beyond methane energy is refused; exit
1 on low electrical efficiency or high flare share), `chp runs`,
`chp summary` (energy-weighted efficiency, availability, flare),
`chp trend` (monthly efficiency), `chp compare` (rank plants by
electrical efficiency).

CHP dispatch: `dispatch unit-add` (capacity, minimum load/run,
start cost, heat ratio), `dispatch unit-curve` (part-load
efficiency points as `--points 50:30,75:36,100:40`),
`dispatch unit-list`, `dispatch unit-show`,
`dispatch unit-status` (supervisor), `dispatch plan`
(supervisor; hourly merit-order plan from biogas, methane, flat
site/heat demand and import/export/heat prices in USD per kWh,
with an optional peak import window; exit 1 on unmet heat, no
generation or a curveless unit left out), `dispatch plan-show`
(exit 1 with plan problems), `dispatch plan-list`,
`dispatch actual` (record the day against a plan; output beyond
methane energy is refused, exit 1 outside tolerance),
`dispatch variance` (exit 1 when actuals are missing or outside
the 10% tolerance), `dispatch summary` (planned value and actual
coverage; exit 1 while partial), `dispatch compare` (rank
plants by planned net value per m3 of gas).

Heat recovery: `heat source-add` (jacket/exhaust/effluent source
with recoverable efficiency), `heat source-list`,
`heat source-status` (supervisor), `heat sink-add`
(sludge-feed/building/digester sink with priority),
`heat sink-list`, `heat sink-status` (supervisor),
`heat record` (daily recovered-versus-demand balance; recovered
heat beyond installed recoverable capacity and boiler heat
beyond demand are refused, exit 1 on unmet heat, boiler
dependence, dumped surplus or low effectiveness), `heat days`,
`heat summary` (energy-weighted effectiveness and boiler share;
exit 1 with no days), `heat trend` (monthly effectiveness),
`heat compare` (rank plants by effectiveness), `heat capacity`
(recoverable kW against active sink demand; exit 1 when demand
is not covered), `heat cold-snap` (demand projected from the
plant's own temperature slope and expected boiler need; exit 1
when partial or boiler heat is needed).

Nutrients: `nutrients target-set` (effluent TN/TP/ammonia limits
from a date), `nutrients targets`, `nutrients record` (exit 1 on
target breach, carbon-limited denitrification, low residual
alkalinity, cold nitrification risk or an aerated anoxic zone),
`nutrients readings`, `nutrients summary` (load-weighted removal,
breach days, chemical use), `nutrients trend` (monthly removal),
`nutrients compare` (rank plants by nitrogen removal),
`nutrients dosing-plan` (carbon, ferric and alkalinity estimates
with constants stated), `nutrients cold-outlook` (recorded
performance near a forecast temperature; exit 1 with no similar
days).

Dosing optimisation: `dose-opt trial-add` (dated dose-response
trial per plant/chemical/parameter; exit 1 on negative removal or
dose without removal), `dose-opt trials`, `dose-opt fit`
(saturating diminishing-returns curve by least squares, with
confidence; exit 1 when data is thin), `dose-opt recommend`
(dose for a target effluent with chemical cost per kg removed,
sensitivity and over/under-dose flags; exit 1 when partial,
unreachable, over- or under-dosing), `dose-opt summary`
(load-weighted removal and unit cost), `dose-opt trend`
(monthly dose, removal and unit cost), `dose-opt compare`
(rank plants by cost per kg removed).

Sewer flushing: `flushing route-add` (ordered route over pipes
in one catchment, with interval, target cleansing velocity,
crew size and criticality), `flushing routes`,
`flushing route-show`, `flushing route-status`,
`flushing segment-add` (in-service pipe of the route's
catchment at a sequence), `flushing segments`,
`flushing sediment-add` (depth against diameter and grade;
exit 1 on heavy sediment), `flushing sediment`,
`flushing risk` (length-weighted and worst-segment sediment
risk; exit 1 when partial or high/severe), `flushing schedule`
(active routes by priority; high risk shortens the effective
interval; exit 1 when overdue or partial), `flushing due`
(never flushed, overdue or due within a horizon),
`flushing budget` (water at three pipe volumes, crew hours
and integer-cent cost for routes due in a horizon),
`flushing event-add` (water volume, velocity reached, sediment
depth before/after, crew hours and integer-cent cost; exit 1
below target velocity or on low removal), `flushing events`,
`flushing effectiveness` (removal and repeat-blockage change
against the equally long prior period), `flushing summary`,
`flushing trend` (monthly events, removal, water and cost),
`flushing compare` (rank catchments by mean sediment removal).

Standby fuel: `fuel tank-add` (tank for a generator at a
plant, with capacity, reserve and reorder levels, full-load
burn and integer-cent unit cost), `fuel tanks`,
`fuel tank-show`, `fuel tank-status`, `fuel reading-add`
(dipped level; exit 1 at or below reserve/reorder),
`fuel readings`, `fuel delivery-add` (invoiced litres against
dipped gain; exit 1 beyond two-percent variance),
`fuel deliveries`, `fuel consumption-add` (litres against
expected burn at the stated load; exit 1 on excessive burn),
`fuel consumption`, `fuel quality-add` (water and sediment
against limits, with polishing litres; exit 1 on failure),
`fuel quality`, `fuel autonomy` (hours above reserve at a
stated load against a target), `fuel reorder` (fill volume,
integer-cent order cost and days of cover), `fuel summary`,
`fuel watchlist` (low, stale, untested or short-autonomy
tanks, worst first), `fuel reconciliation` (book-versus-dipped
totals over a period), `fuel trend` (monthly deliveries,
consumption and delivery cost).

Valorisation: `valorisation outlet-add` (route contract with
acceptance ceilings, capacity and per-tonne pricing),
`valorisation outlet-list`, `valorisation outlet-show`,
`valorisation outlet-status` (supervisor), `valorisation batch-add`
(washed grit/screenings lot with mass balance and derived grade;
exit 1 on a reject grade), `valorisation batch-list`,
`valorisation batch-show`, `valorisation batch-status`,
`valorisation route-check` (batch eligibility at an outlet; exit 1
when ineligible), `valorisation dispatch-add` (accepted loads must
meet route/contract criteria and capacity; rejected loads record
haul only and exit 1), `valorisation dispatches`,
`valorisation summary` (diversion from landfill, revenue and
avoided cost against gate/haul; exit 1 when partial or loads were
rejected), `valorisation trend`, `valorisation compare` (rank
plants by diversion).

Effluent reuse: `reuse tier-add` (quality tier per use, rank 1 is
highest quality), `reuse tier-limit` (per-parameter limit,
supervisor), `reuse tier-list`, `reuse tier-show`,
`reuse tier-status`, `reuse scheme-add` (customer, contracted
demand and price against a tier), `reuse scheme-list`,
`reuse scheme-show`, `reuse scheme-status` (hold requires a
reason, supervisor; exit 1 on hold), `reuse assess` (dated
quality assessment with repeatable `--result parameter=value`,
supply against demand; exit 1 on quality or supply problems),
`reuse assessments`, `reuse incident-add` (optionally holds the
scheme; exit 1), `reuse incidents`, `reuse incident-status`
(closing requires date and resolution), `reuse recommend`
(upgrade/downgrade/stay from the latest assessment; exit 1 on
downgrade, hold advice or no assessment), `reuse summary`
(compliance, fulfilment and revenue; exit 1 when partial,
noncompliant or schemes are on hold), `reuse trend`,
`reuse compare` (rank plants by compliance).

Pump energy: `pump-opt station-add` (flow, wet-well and starts
constraints), `pump-opt station-list`, `pump-opt station-status`
(supervisor), `pump-opt duty-add` (duty/assist/standby pump asset
with rated flow, head, power and speed range),
`pump-opt duty-list`, `pump-opt curve-add` (efficiency curve
point), `pump-opt curve-list`, `pump-opt tariff-add` (priced
tariff window, overnight wraps), `pump-opt tariff-list`,
`pump-opt optimise` (cheapest feasible duty/assist selection and speed
setpoint for a target flow/head; specific energy per m3 and per
metre of head, savings against the worst feasible selection;
constraint breaches refuse), `pump-opt runs`, `pump-opt summary`
(energy and savings; exit 1 when partial), `pump-opt trend`,
`pump-opt compare` (rank plants by specific energy).

Chemical supply: `chem-supply supplier-add` (lead time),
`chem-supply supplier-list`, `chem-supply supplier-status`
(supervisor), `chem-supply contract-add` (primary/alternate
contract per plant and chemical), `chem-supply contract-list`,
`chem-supply contract-status` (supervisor),
`chem-supply delivery-add` (contracted delivery; status derives
from accepted quantity, exit 1 when late, partial or rejected),
`chem-supply delivery-list`, `chem-supply cover` (stock cover
days from dosing history; exit 1 below lead time or partial),
`chem-supply reorder` (reorder point and safety stock; exit 1
when an order is needed), `chem-supply risk` (shortage risk
score; exit 1 on high or critical risk),
`chem-supply dual-check` (dual-sourcing coverage; exit 1 when
not dual-sourced), `chem-supply reliability` (supplier on-time,
fill and lead-time stats; exit 1
below 95% on-time or partial), `chem-supply summary` (deliveries,
spend and at-risk chemicals; exit 1 when partial or at risk),
`chem-supply trend`, `chem-supply compare` (rank plants by
on-time deliveries).

Odour dispersion: `dispersion source-add` (emission source with
odour/H2S rates), `dispersion source-list`,
`dispersion source-show` (runs, exceeding runs, open complaints
for its kind), `dispersion source-status`,
`dispersion receptor-add` (distance, bearing, threshold),
`dispersion receptor-list`, `dispersion receptor-show`,
`dispersion scenario-add` (wind, stability class, frequency),
`dispersion scenario-list`, `dispersion scenario-show`,
`dispersion run` (Gaussian-plume screening prediction and
odour-hour estimate; exit 1 over threshold), `dispersion runs`,
`dispersion run-show`, `dispersion mitigation-add`
(cover/scrubber efficiency and cost), `dispersion mitigations`,
`dispersion mitigation-status`, `dispersion mitigation-compare`
(before/after one run; exit 1 if still over threshold),
`dispersion summary` (exceedance, worst source/receptor,
mitigations, complaints; exit 1 when partial, exceeding or
complaints are open), `dispersion trend`, `dispersion compare`
(rank plants by exceedance).

Trade-effluent risk: `trade-risk assess` (weighted 0-100 score
from load variability, toxic/inhibitory substances, compliance
breaches and spills, with band and inspection interval; exit 1
on high/critical or partial data), `trade-risk list`,
`trade-risk show`, `trade-risk history` (score movement for one
consent), `trade-risk watchlist` (latest score per consent at
or above a floor, worst first; exit 1 when non-empty),
`trade-risk due` (inspections due; exit 1 when any),
`trade-risk inspection-add`, `trade-risk inspections`,
`trade-risk summary` (bands, worst consents, inspections; exit
1 when partial or high/critical present), `trade-risk trend`,
`trade-risk compare` (rank plants by mean risk).

Asset resilience: `resilience assess-add` (consequence x likelihood
on a 5x5 matrix, score 1-25 with low/moderate/high/extreme bands;
exit 1 on high or extreme), `resilience assess-list`,
`resilience exposure-set` (flood, heat, drought or storm-surge
level 1-5 per plant or asset and scenario; exit 1 at level 4+),
`resilience exposures`, `resilience option-add` (adaptation option
with cost and risk-reduction percentage; residual score and cost
per risk point derived), `resilience option-list`,
`resilience option-status` (supervisor; implementing requires its
date), `resilience plan-add`, `resilience plan-list`,
`resilience plan-show` (budget headroom; exit 1 when over budget),
`resilience plan-status` (supervisor), `resilience action-add`
(priority, due date, owner, optional linked option),
`resilience action-list` (exit 1 when any action is overdue),
`resilience action-status`, `resilience summary` (current and
residual risk, hazard levels, adaptation spend, overdue actions;
exit 1 when partial, extreme risk or overdue work),
`resilience trend`, `resilience compare` (rank plants by average
residual risk, lowest first).

Sewer CCTV: `cctv codes` (the internal defect code table:
structural and service categories with severity grades 1-5),
`cctv survey-add` (a complete survey must cover 95% of the
segment), `cctv survey-list`, `cctv survey-show` (exit 1 at
overall grade 4+), `cctv defect-add` (coded observation with
chainage and clock position; exit 1 at severity 4+), `cctv defects`,
`cctv grade` (segment structural/service grades and the
lining/replacement/cleaning recommendation from the latest
survey; exit 1 when partial or grade 4+), `cctv coverage`
(length-weighted surveyed share; exit 1 below 50%),
`cctv summary` (grade distribution, defect density, advice mix),
`cctv trend`, `cctv compare` (rank plants by coverage).

Lab capacity: `lab-capacity resource-add` (instrument or bench with
daily sample capacity per method group), `lab-capacity resource-list`,
`lab-capacity resource-show`, `lab-capacity resource-status`
(supervisor; exit 1 unless active), `lab-capacity analyst-add`,
`lab-capacity analyst-list`, `lab-capacity analyst-skill` (certify a
method-group skill with optional expiry), `lab-capacity shift-add`,
`lab-capacity day-record` (recorded demand/completed/backlog and
relief cost; exit 1 with a closing backlog), `lab-capacity forecast`
(sampling-schedule demand against effective resource/analyst
capacity; exit 1 on excess), `lab-capacity utilisation` (recorded
demand against capacity; exit 1 over capacity), `lab-capacity backlog`
(open lab jobs by bench and age; exit 1 when overdue),
`lab-capacity cost-compare` (overtime versus outsourcing for the
forecast excess, exact cents), `lab-capacity what-if` (extra
instrument/analyst capacity against the bottleneck),
`lab-capacity summary`, `lab-capacity trend`, `lab-capacity compare`
(rank plants by completion).

Analytical methods: `lab-method method-add` (parameter, technique,
reporting limit, QC target/SD, review interval), `lab-method method-list`,
`lab-method method-show`, `lab-method method-status` (supervisor;
validated needs a passing study, approved an uncertainty budget),
`lab-method method-review` (supervisor), `lab-method study-add`
(linearity, LOD/LOQ, recovery or precision study judged against
stated bands; exit 1 unless pass), `lab-method budget-add`,
`lab-method component-add` (distribution-divided standard
uncertainty, root-sum-square combined, expanded at k=2 by default),
`lab-method budget-show`, `lab-method qc-add` (Westgard-style
1_3s/2_2s/R_4s/4_1s/10x rejects, 1_2s warning; exit 1 unless
accept), `lab-method qc-chart`, `lab-method review-due` (exit 1
when overdue), `lab-method summary`, `lab-method trend`,
`lab-method compare` (rank plants by validation pass rate).

Trade-effluent charging depth: `trade-charging campaign-add`
(planned strength sampling for a consent period),
`trade-charging campaign-list`, `trade-charging campaign-show`,
`trade-charging campaign-status` (supervisor; completing short of
plan is refused), `trade-charging sample-add` (composite kinds
need 2+ aliquots over a window), `trade-charging sample-list`,
`trade-charging sample-status` (reject; exit 1),
`trade-charging campaign-progress` (planned versus taken with
aliquot-weighted strength; exit 1 when short),
`trade-charging strength-profile` (campaign and discharge-day
strength side by side; exit 1 when partial),
`trade-charging adjustment-add` (draft credit/debit note),
`trade-charging adjustment-list`, `trade-charging adjustment-show`,
`trade-charging adjustment-transition` (supervisor; approver
cannot be the requester), `trade-charging effective-total`
(charge plus applied notes; exit 1 with approved notes pending),
`trade-charging reconciliation-add` (estimated charge against
the current discharge record; exit 1 on variance),
`trade-charging reconciliation-list`,
`trade-charging reconciliation-show`,
`trade-charging reconciliation-transition` (supervisor),
`trade-charging forecast` (next charge from a stated basis
window; exit 1 when strength was assumed),
`trade-charging tariff-what-if` (re-price a period under an
alternative tariff), `trade-charging tariff-compare` (effective
cents per m3 by consent; exit 1 when an active consent has no
charge), `trade-charging arrears` (unpaid trade invoices aged
by customer; exit 1 when overdue), `trade-charging trend`
(monthly totals for one consent), `trade-charging compare`
(by plant or customer), `trade-charging watchlist` (no tariff,
stale or missing strength, missing campaign samples, repeated
surcharges, draft charges; exit 1 when flagged),
`trade-charging statement` (customer charges, effective and
outstanding), `trade-charging summary` (charging health by
plant and period; exit 1 on missing samples or disputes).

Storm compliance returns: `storm-compliance target-add`
(supervisor; spill, duration and dry-spill ceilings per catchment,
effective-dated, overlaps refused), `storm-compliance target-list`,
`storm-compliance target-show`, `storm-compliance monitor-record`
(daily rainfall and event-duration monitor uptime; exit 1 below
90 percent uptime), `storm-compliance monitor-list`,
`storm-compliance period-add` (monthly or annual return period),
`storm-compliance period-list`, `storm-compliance period-show`
(exit 1 when partial), `storm-compliance period-freeze` (freeze
one snapshot per catchment against the target in force and seed
the preparation checklist), `storm-compliance check-set` (exit 1
while checks are pending or failed; waivers need a reason),
`storm-compliance period-sign-off` (supervisor; preparer cannot
sign their own return), `storm-compliance period-submit`
(supervisor; exit 1 when submitted late),
`storm-compliance period-supersede` (supervisor; exit 1),
`storm-compliance investigation-open` (dry-weather spill case;
exit 1 without an owner), `storm-compliance investigation-list`
(exit 1 with overdue cases), `storm-compliance investigation-show`,
`storm-compliance investigation-status` (root cause and finding
required to close; exit 1 when escalated),
`storm-compliance classification` (compliant, at-risk, breach or
unclassified against the target in force; exit 1 unless compliant
and complete), `storm-compliance rainfall-adjusted` (spills and
duration per 100mm of rain), `storm-compliance completeness`
(weighted coverage, duration and checklist score),
`storm-compliance dry-spills` (exit 1 with uninvestigated dry
spills), `storm-compliance watchlist` (breaches, missing
durations, coverage, overdue cases and returns; exit 1 with
items), `storm-compliance summary`, `storm-compliance trend`,
`storm-compliance compare` (rank plants by rainfall-adjusted
spills), `storm-compliance catchment-compare`,
`storm-compliance year-on-year`.

Sludge logistics: `sludge-logistics storage-add` (silo/tank/bay/
lagoon wet capacity), `sludge-logistics storage-list`,
`sludge-logistics storage-show` (exit 1 at 85% full or not active),
`sludge-logistics storage-status` (supervisor; retiring needs an
empty unit), `sludge-logistics level-record` (one dated level per
unit-day), `sludge-logistics storage-forecast` (days of storage at
recent production; exit 1 when partial or under seven days),
`sludge-logistics vehicle-add` (wet capacity, dry-solids band,
fixed plus round-trip per-kilometre load pricing, fleet CO2 factor),
`sludge-logistics vehicle-list`, `sludge-logistics vehicle-show`,
`sludge-logistics vehicle-status` (supervisor; exit 1 unless
available), `sludge-logistics availability-set` (loads a vehicle may
run one day; unstated days default to its daily maximum),
`sludge-logistics availability-list`, `sludge-logistics run-create`
(weekly run, cost/emissions/balanced objective with a stated carbon
price), `sludge-logistics run-list`, `sludge-logistics run-show`
(exit 1 with unassigned tonnage), `sludge-logistics run-build`
(stated greedy assignment of batches to outlet and vehicle load
under capacity, dry-solids, slot and urgent-storage constraints;
unplaceable tonnage is an explicit unassigned row, exit 1),
`sludge-logistics run-freeze` (supervisor; freezes inputs and
assignments, exit 1 when partial), `sludge-logistics run-cancel`
(supervisor), `sludge-logistics delivery-record` (actual wet tonnes
and cost against a frozen assignment),
`sludge-logistics fleet-schedule` (loads per vehicle-day against
availability),
`sludge-logistics consolidation` (load fill, multi-batch and
cross-plant vehicle-days; exit 1 on low-fill loads),
`sludge-logistics backhaul` (return-leg pickup opportunities with a
stated detour saving; exit 1 when none),
`sludge-logistics run-compare` (two runs as alternatives),
`sludge-logistics run-variance` (planned versus delivered),
`sludge-logistics summary`,
`sludge-logistics trend`, `sludge-logistics compare` (rank plants by
cost per dry tonne), `sludge-logistics watchlist` (storage near
full, ageing unassigned batches, outlet capacity shortfalls; exit 1
with entries).

Sediment management: `sediment campaign-add` (survey campaign over
one catchment window with a target pipe count),
`sediment campaign-list`, `sediment campaign-show` (coverage and
mean bore loss), `sediment campaign-status` (supervisor; a campaign
with no surveys cannot complete), `sediment survey-add` (depth,
grade and surveyed length for one pipe inside the window; exit 1
on heavy sediment), `sediment accumulation` (rate in mm/year
between the two latest surveys per pipe and months to the stated
30% action bore share; exit 1 when partial or already at action),
`sediment prioritise` (cleansing score with stated weights: bore
loss 45, gradient 20, diameter 15, blockage history 20 over 1095
days; unsurveyed pipes named, exit 1 when partial or at watch
score 60), `sediment package-add` (cleansing work package with
method, estimated cost and crew hours), `sediment package-item-add`
(snapshots the latest surveyed depth as before evidence),
`sediment package-show` (exit 1 while unverified),
`sediment package-status` (supervisor; cannot complete with
unverified items), `sediment verify` (after depth and removed kg;
passes only at residual at most 10% of bore and at least 50%
reduction), `sediment summary`, `sediment trend`,
`sediment compare` (rank catchments by mean bore loss),
`sediment watchlist` (score at least 60 or bore loss at least 30%).

Disinfection byproducts: `dbp location-add` (sampling location
with kind and interval), `dbp location-list`,
`dbp location-status` (supervisor; exit 1 unless active),
`dbp result-add` (four THM and five HAA species in ug/L with dose,
residual, TOC, temperature and pH; exit 1 above the stated total
THM 80 ug/L or HAA5 60 ug/L limits), `dbp result-list`,
`dbp lraa` (locational running annual average as the mean of four
quarterly means against the stated limits; exit 1 when partial or
above a limit), `dbp formation` (Pearson correlation of THM/HAA5
with dose, residual, TOC, temperature and pH; exit 1 under three
results), `dbp investigation-add`, `dbp investigation-list`,
`dbp investigation-status` (supervisor; closing requires a
resolution), `dbp summary`, `dbp trend`, `dbp compare` (rank plants
by mean total THM), `dbp watchlist` (LRAA at least 80% of a limit,
overdue result, or open investigation).

Whole-effluent toxicity: `toxicity programme-add` (species, acute
or chronic kind, endpoint, interval, permit-style toxic-unit
limit and control-survival minimum; species/kind/endpoint
combinations are validated against the register),
`toxicity programme-list`, `toxicity programme-show`,
`toxicity programme-status` (supervisor; exit 1 unless active),
`toxicity programme-limit` (supervisor; restate the TU limit and
control minimum), `toxicity species` (the species register with
the stated model), `toxicity test-add` (sample and bench
conditions; impossible values refused, quality failures recorded
and judged at evaluation), `toxicity test-list`,
`toxicity test-show`, `toxicity test-void` (supervisor, stated
reason; exit 1), `toxicity dilution-add` (effluent percentage,
replicates, mean/SD response; 0% is the control row),
`toxicity dilution-list`, `toxicity evaluate` (inhibition against
the control mean; LC50/EC50 by linear interpolation in
effluent-percent space at 50% inhibition, never extrapolated;
TUa = 100/LC50 acute, TUc = 100/NOEC chronic; a dilution is
significant at at least 20% inhibition with the shortfall above
twice the standard error of the difference, giving NOEC/LOEC;
invalid when control survival is below the programme minimum,
control CV exceeds 30%, dissolved oxygen is below 4 mg/L,
temperature is outside 20-26 C or pH outside 6-9; partial
without a control row or under three effluent dilutions, and
when toxic units are only bounded either side of the limit;
exit 1 when partial, invalid or above the TU limit),
`toxicity retest-add` (stated reason and owner, optional due
date), `toxicity retest-list`, `toxicity retest-show`,
`toxicity retest-status` (supervisor; scheduling requires a due
date, completing requires a same-programme replacement test),
`toxicity compliance` (latest valid verdict and exceedance rate
for a programme; exit 1 when partial or non-compliant),
`toxicity history`, `toxicity exceedances`, `toxicity invalid`,
`toxicity due` (interval clock runs from the latest valid test),
`toxicity summary`, `toxicity trend`, `toxicity compare` (rank
plants by maximum toxic units), `toxicity watchlist` (latest
valid TU at least 80% of the limit, latest test invalid, overdue
programme test, or open retest).

Outfall and diffuser management: `outfall add` (receiving water,
water kind, consent reference, diffuser ports/diameter/depth,
minimum dilution factor and port-availability floor, inspection
interval), `outfall list`, `outfall show`, `outfall status`
(supervisor; exit 1 unless active), `outfall consent`
(supervisor; restate the consent reference and both floors),
`outfall inspection-add` (ports inspected/blocked/damaged and
worst single-port blockage; availability is available ports as
a percentage of ports inspected, coverage is inspected ports
as a percentage of all diffuser ports, and partial coverage
exits 1), `outfall inspection-list`, `outfall inspection-show`,
`outfall plume-add` (measured dilution at the mixing-zone edge
under a stated tide state and method; exit 1 below the consent
minimum dilution), `outfall plume-list`, `outfall plume-show`,
`outfall campaign-add` (planned maintenance with owner and
window), `outfall campaign-list`, `outfall campaign-show`,
`outfall campaign-status` (supervisor; completing refuses
while tasks are open), `outfall task-add` (due inside the
campaign window), `outfall task-list`, `outfall task-status`,
`outfall tide-add` (tide-window discharge; overlapping planned
or active windows on one outfall are refused),
`outfall tide-list`, `outfall tide-show`, `outfall tide-status`
(completing requires the actual volume; utilisation is actual
as a percentage of planned), `outfall compliance` (latest
inspection and plume verdicts against both consent floors;
partial coverage or missing data is never compliant),
`outfall summary`, `outfall trend`, `outfall compare` (rank
plants by mean dilution ratio to consent), `outfall watchlist`
(availability or dilution near or below a consent floor,
partial latest inspection, overdue or never inspected, no
plume observation), `outfall due` (inspection interval clock
runs from the latest inspection).

Sewer rehabilitation: `rehab candidate-assess` (score one pipe
from the worse of latest inspection/CCTV grade 35, criticality
20, consequence of failure 25 and hydraulic deficiency 20 from
peak-DWF utilisation of Manning capacity; exit 1 when partial
or high/critical), `rehab candidate-add` (snapshot the score;
overrides need a written basis), `rehab candidate-list`,
`rehab candidate-show`, `rehab ranking` (latest candidate per
pipe, unassessed pipes named), `rehab programme-add` (catchment
budget envelope with minimum score), `rehab programme-list`,
`rehab programme-show` (envelope committed/remaining; exit 1
before generation), `rehab programme-generate` (score-order
schemes inside the envelope, deferred and excluded candidates
named with reasons; once only), `rehab programme-status`
(supervisor; approval needs generation, completion needs no
live schemes), `rehab scheme-add`, `rehab scheme-list`,
`rehab scheme-show` (exit 1 without a selected option),
`rehab scheme-status` (supervisor; proposed, approved,
scheduled, delivered, verified with stage gates),
`rehab option-seed` (patch/lining/replacement from stated
profiles), `rehab option-add`, `rehab option-select` (reprices
the scheme; proposed stage only), `rehab options` (whole-life
cost per design-life year), `rehab verify-add` (post-rehab
grade; passes at grade at most 2 and improved, exit 1 on a
failing record), `rehab benefit-add` (measured infiltration
before/after with collapses-avoided estimate on stated grade
hazards), `rehab benefits` (latest per scheme, never summed
per visit), `rehab summary`, `rehab trend`, `rehab compare`
(rank catchments by infiltration reduction), `rehab watchlist`
(delivered unverified, no selected option, past planned end).

Permit forecasting: `permit-forecast forecast` (recent effluent
lab trend bucketed by the limit averaging period, projected
breach date, headroom, breach probability and risk band; exit 1
when partial or breached/high risk), `permit-forecast watchlist`
(every active permit limit across plants ranked by risk),
`permit-forecast scenario` (forecast under a percentage load
reduction, with the reduction required to hold the horizon
projection at the limit), `permit-forecast snapshot-add`
(freeze a forecast with its assumptions; supervisor),
`permit-forecast snapshots`.

Permit-limit forecasting: `permit-limit term-add` (draft a consent
limit term: determinand, percentile/absolute/mean kind, averaging
period, rolling window, alert fraction and effective window),
`permit-limit term-list`, `permit-limit term-show`,
`permit-limit term-status` (activate, supersede or retire;
supervisor; activation refuses an overlapping active term),
`permit-limit register-summary`, `permit-limit forecast`
(log-trend plus residual-spread projection of the assessed
percentile, headroom, breach probability and risk band; exit 1
when partial or an alert is due), `permit-limit run-add` (freeze
a forecast run, optionally raising its threshold alert),
`permit-limit run-list`, `permit-limit run-show`,
`permit-limit run-supersede`, `permit-limit verify` (score a run
against the effluent results that arrived; exit 1 unless
accurate), `permit-limit verification-list`,
`permit-limit accuracy` (bias, MAPE and within-20% rate),
`permit-limit headroom` (latest projected headroom per in-force
term, tightest first), `permit-limit risk-register` (worst-term
breach-risk scoring per consent), `permit-limit alert-list`
(exit 1 while any alert is open), `permit-limit alert-status`
(acknowledge or resolve an alert).

Blower optimisation: `blower add` (rated airflow/power, turndown
floor, design transfer efficiency), `blower list`, `blower show`,
`blower status`, `blower observe` (dated DO/airflow/power against
BOD and nitrogen removed; exit 1 on over/under-aeration, rated or
turndown breach, implausible or low transfer efficiency, high
specific energy), `blower observations`, `blower setpoint`
(nitrifier-kinetics DO setpoint with required airflow, power and
cost; exit 1 when partial or over/under-aerating), `blower staging`
(cheapest feasible combination under an affine part-load model,
with turndown ratio and restaging saving), `blower summary`
(load-weighted transfer efficiency and kWh per kg O2/BOD/nitrogen),
`blower trend`, `blower compare` (rank plants by specific energy).

Biosolids QA: `biosolids-qa sample-add` (pathogens, metals,
nutrients, dry solids and stability judged worst-parameter
against the disposal route; exit 1 unless pass; retests supersede
a non-pass sample), `biosolids-qa samples`,
`biosolids-qa sample-show`, `biosolids-qa limits`,
`biosolids-qa batch` (latest
verdict, eligible routes, release state), `biosolids-qa decide`
(release/hold/reject on the latest sample; supervisor; a failed
batch cannot be released), `biosolids-qa decisions`,
`biosolids-qa summary`, `biosolids-qa trend`,
`biosolids-qa cohorts` (outcomes by disposal route),
`biosolids-qa compare`
(rank plants by pass rate).

Storm tanks: `storm-tank add`, `storm-tank list`,
`storm-tank show`, `storm-tank status` (a tank holding stored
flow cannot leave service), `storm-tank event` (fill/empty/spill/
inspect/clean with level accounting; fills past capacity are
refused, spills exit 1), `storm-tank events`,
`storm-tank summary` (fills, spills, emptying performance),
`storm-tank readiness` (available storage, overdue emptying;
exit 1 when not ready), `storm-tank emptying-plan`,
`storm-tank capacity-check` (available storage against forecast
runoff).

Flow meters: `flow-meter add`, `flow-meter list`,
`flow-meter show`, `flow-meter status`, `flow-meter check`
(reference comparison; result derives from stated accuracy and a
fail marks the meter suspect), `flow-meter checks`,
`flow-meter due` (overdue and never-calibrated meters),
`flow-meter correction` (median-error correction factor),
`flow-meter drift` (signed-error drift projection),
`flow-meter summary`, `flow-meter corrected-total` (corrected
total with uncertainty band).

Membrane: `membrane add`, `membrane list`, `membrane show`,
`membrane status`, `membrane record` (temperature-corrected
permeability; exit 1 on TMP, flux or turbidity problems),
`membrane readings`, `membrane clean`, `membrane cleans`,
`membrane summary`, `membrane fouling` (linear projection to a
cleaning threshold since the last clean), `membrane compare`
(rank trains by permeability), `membrane capacity` (design
capacity against a requirement).

FOG: `fog trap-add`, `fog traps`, `fog trap-show`,
`fog trap-status`, `fog inspect` (25%-full rule; advisory past
25%, enforcement and blocked past 50%), `fog inspections`,
`fog service`, `fog services`, `fog due` (overdue and
never-serviced traps), `fog fill-rate` (evidence-based service
interval), `fog summary` (fleet, enforcement, volume removed).

Lining: `lining project-add`, `lining projects`,
`lining project-show`, `lining project-status`,
`lining run-add`, `lining runs`, `lining run-show`,
`lining run-advance` (install/cure/test/accept; acceptance needs
a passing CCTV or pressure test), `lining qa`,
`lining qa-tests`, `lining summary` (metres by stage, budget),
`lining forecast`, `lining rehab-summary`.

Lab turnaround SLAs: `lab-sla policy-add` (turnaround hours
owed per plant and priority from an effective date),
`lab-sla policies`, `lab-sla policy` (in force on a date; exit
1 when none), `lab-sla receive` (due time snapshots the policy
in force), `lab-sla start`, `lab-sla report` (exit 1 on
breach), `lab-sla cancel`, `lab-sla jobs`, `lab-sla show`,
`lab-sla verdict` (elapsed/remaining hours; exit 1 on breach),
`lab-sla summary` (on-time %, mean/median turnaround, breaches
by priority and parameter), `lab-sla trend` (monthly on-time
rate), `lab-sla backlog` (open jobs by age; exit 1 when
overdue), `lab-sla forecast` (breach risk within the horizon),
`lab-sla compare` (rank plants by on-time rate).

Sludge age: `sludge-age record` (SRT from inventory over all
solids leaving, F:M, SVI; exit 1 on low/excessive SRT, bulking
risk or F:M outside band), `sludge-age readings`,
`sludge-age summary`, `sludge-age trend`,
`sludge-age wasting-plan` (waste flow to hold a target SRT),
`sludge-age compare` (rank plants by mean SRT).

Clarifier: `clarifier add`, `clarifier list`,
`clarifier show`, `clarifier status`, `clarifier record`
(surface overflow and solids loading rates, blanket depth;
exit 1 on overload), `clarifier readings`,
`clarifier summary`, `clarifier capacity` (hydraulic capacity
against peak flow).

Filter: `filter add`, `filter list`, `filter show`,
`filter status`, `filter record` (filtration rate, TSS removal,
headloss; exit 1 on overload or target breach),
`filter readings`, `filter backwash`, `filter backwashes`,
`filter summary` (including backwash-water share),
`filter trend`, `filter capacity` (hydraulic capacity against
peak flow).

Primary: `primary add`, `primary list`, `primary show`,
`primary status`, `primary record` (overflow rate, retention,
TSS/BOD removal, solids captured vs withdrawn; exit 1 on poor
capture or lagging withdrawal), `primary readings`,
`primary summary`, `primary capacity` (hydraulic capacity
against peak flow).

Thickener: `thickener add`, `thickener list`,
`thickener show`, `thickener status`, `thickener record`
(capture, thickened solids, supernatant quality and polymer
per tonne dry solids; exit 1 below target), `thickener readings`,
`thickener summary`, `thickener trend`.

Training: `training course-add` (kind, duration, validity in
months, optional `--required-for-role` licence level or `all`),
`training courses`, `training course-show`, `training enrol`
(a live enrolment on the same course is refused),
`training enrolments`, `training record` (attendance; a score
passes at 70% and expiry is computed from course validity, a
fail exits 1), `training cancel`, `training matrix`
(current/expired/missing per required course, by `--plant`
roster or `--role`; exit 1 on gaps), `training expiring`
(exit 1 when a pass has already expired), `training summary`
(pass rate, mean score, coverage; exit 1 on gaps or partial),
`training transcript` (one operator's enrolments, hours and
gaps), `training forecast` (seats and hours needed for gaps
plus passes expiring in the horizon; exit 1 when seats are
needed).

Grit: `grit add`, `grit list`, `grit show`, `grit status`,
`grit record` (capture kg per megalitre against the stated
benchmark, volatile share past 15% is poorly washed; exit 1 on
problems), `grit readings`, `grit removal-add`, `grit removals`,
`grit summary` (flow-weighted capture, poorly washed days;
exit 1 when partial or poorly washed), `grit trend` (monthly
capture and volatile share), `grit compare` (rank units by
capture rate), `grit capacity` (primary channel/vortex/detritor
design flow against peak flow; classifiers and washers excluded).

Return liquors: `return-liquors record` (centrate and
supernatant ammonia load as a share of influent load; exit 1
past 25% share or a near-full balance tank),
`return-liquors readings`, `return-liquors summary`,
`return-liquors trend`, `return-liquors balancing-plan`
(metering rate to spread returns over chosen hours),
`return-liquors compare` (rank plants by return share).

Receiving water: `receiving add` (signed distance from the
outfall, negative upstream), `receiving list`, `receiving show`,
`receiving status`, `receiving limit-add` (dated maximum or
minimum per parameter), `receiving limits`, `receiving record`
(unit checked per parameter; exit 1 on exceedance of the limit
in force), `receiving readings`, `receiving summary`
(exceedances and mean/max per parameter; exit 1 when partial or
exceeding), `receiving impact` (paired upstream/downstream
means, delta and deterioration flag; exit 1 on deterioration or
partial), `receiving trend` (monthly means and exceedances),
`receiving compare` (rank sites by exceedance rate).

Sludge routes: `sludge-route outlet-add` (weekly wet-tonne
capacity, gate fee and haul rate in USD, accepted cake
dry-solids band), `sludge-route outlets`,
`sludge-route outlet-show`, `sludge-route outlet-status`
(refused with undelivered confirmed allocations; supervisor),
`sludge-route quote` (gate/haul split, cost and CO2 per dry
tonne; exit 1 when infeasible, with reasons),
`sludge-route alternatives` (cheapest feasible outlet first),
`sludge-route plan-add` (Monday week start),
`sludge-route plans`, `sludge-route plan-show`,
`sludge-route plan-build` (cheapest-feasible assignment within
outlet capacity, splitting batches; repeat `--batch` or omit
for every eligible batch; unassigned cake reported, exit 1),
`sludge-route plan-confirm` and `sludge-route plan-cancel`
(supervisor), `sludge-route actual` (delivered load; the last
one completes the plan), `sludge-route variance` (planned
versus delivered tonnage and cost; exit 1 while outstanding),
`sludge-route schedule` (day-by-day loads plus unplanned
eligible batches), `sludge-route utilisation` (allocated
versus weekly capacity per outlet).

Wet weather: `wet-weather profile-set` (pass-forward capacity,
dry-weather flow, runoff coefficient, optional catchment area
override; supervisor), `wet-weather profiles`,
`wet-weather profile-show`, `wet-weather assess` (rainfall to
runoff, triangular-hydrograph peak, excess volume, storage
headroom hours and drawdown recommendation; exit 1 when
action is needed or storage is unmeasured),
`wet-weather forecast-add` (records the assessment and
supersedes the live forecast), `wet-weather forecasts`,
`wet-weather forecast-show`, `wet-weather actual` (verify
against observed peak and rainfall), `wet-weather accuracy`
(bias, MAE, RMSE, MAPE, within-20% share; exit 1 with fewer
than three verified), `wet-weather trend` (monthly error),
`wet-weather watchlist` (plants ranked by live-forecast risk,
profile/forecast gaps named), `wet-weather drawdown`
(pre-emptive tank emptying spread over stored volume, capped
by emptying rates), `wet-weather summary` (forecasts, spills
and peak recorded flow).

Drought: `drought plan-add` (one low-flow plan per catchment:
normal flow, watch/restriction/severe thresholds, trunk diameter
and self-cleansing velocity; supervisor), `drought plans`,
`drought plan-show` (exit 1 with no observation yet),
`drought plan-status`, `drought observe` (dated flow, rainfall,
temperature and flushing; exit 1 on sediment/odour/no-flow
problems), `drought observations`, `drought assess` (escalate,
hold or step down, low-flow streak, slope days to severe and
flushing due; exit 1 when action is needed), `drought stage-set`
(escalation may skip stages, recovery is one step; supervisor),
`drought stage-history`, `drought water-balance` (dry-day flow
against expected sanitary flow; exit 1 unless balanced),
`drought summary`, `drought trend`, `drought compare` (plans
ranked driest first).

CSO: `cso profile-add` (one spill profile per catchment:
pass-forward, dry-weather flow, storage, runoff coefficient and
consent spills per year; supervisor), `cso profiles`,
`cso profile-show`, `cso profile-status`, `cso assess` (rainfall
and antecedent wetness to spill volume, probability and severity
band; exit 1 on high/severe), `cso forecast-add` (freezes the
assessment and supersedes the live forecast), `cso forecasts`,
`cso forecast-show`, `cso verify` (against a closed overflow
event in the same catchment and window, or explicit actuals;
exit 1 on a miss or false alarm), `cso watchlist` (active
profiles ranked by spill risk for one storm), `cso scenario`
(extra storage, flow transfer or rainfall uplift against the
base storm), `cso accuracy` (Brier score, outcome counts and
volume bias; exit 1 with fewer than three verified),
`cso summary` (forecast counts and consent headroom by year).

Carbon: `carbon report` (kg CO2e per m3 treated and per kg BOD
removed, factors stated in the output; `--electricity-factor`
overrides the grid factor; exit 1 when flow or BOD data is missing),
`carbon trend` (monthly intensity with change versus the prior
month), `carbon compare` (intensity league table across plants).

Carbon accounting: `carbon-ledger factor-add` (versioned emission
factor per energy kind or chemical, `--supersedes` closes the
predecessor), `carbon-ledger factor-list`, `carbon-ledger factor-show`,
`carbon-ledger factor-retire` (supervisor), `carbon-ledger factor-effective`
(factor in force on a date with its basis; exit 1 unless registry),
`carbon-ledger budget-add` (annual plant ceiling, optional baseline),
`carbon-ledger budget-list`, `carbon-ledger budget-show`,
`carbon-ledger budget-status` (supervisor; exit 1 when closed),
`carbon-ledger budget-variance` (year-to-date actuals, pro-rata and
projected landing; exit 1 off track or partial),
`carbon-ledger project-add` (abatement project with capex and expected
savings), `carbon-ledger project-list`, `carbon-ledger project-show`
(payback and realised totals), `carbon-ledger project-status`
(supervisor; completion needs `--completed-on`),
`carbon-ledger saving-record` (realised monthly saving; exit 1 below
expectation), `carbon-ledger saving-list`,
`carbon-ledger ledger-close` (freeze a plant-month with its factor
lines; exit 1 when partial), `carbon-ledger ledger-list`,
`carbon-ledger ledger-show`, `carbon-ledger ledger-restate`
(supervisor; supersedes a frozen month with a stated reason),
`carbon-ledger scope-report` (purchased electricity, direct fuels and
chemical embodied split, factors stated), `carbon-ledger summary`,
`carbon-ledger trend` (frozen months), `carbon-ledger compare` (plants
ranked by projected budget share), `carbon-ledger watchlist`
(over-trajectory plants, stale factors, silent meters; exit 1 with
problems), `carbon-ledger coverage` (meter reporting and factor basis).

Septage: `septage receive`, `septage list`, `septage summary`
(received BOD load with the default strength stated, revenue per
cubic metre, peak day against design flow).

Screenings: `screenings record`, `screenings list`,
`screenings summary` (kg per megalitre treated, unwashed share,
disposal cost per tonne; exit 1 without flow data),
`screenings trend` (monthly mass by kind).

Landbank: `landbank field-add`, `landbank fields`,
`landbank field-status`, `landbank apply` (refused when rolling
twelve-month nitrogen or phosphorus loading would pass the field
ceiling), `landbank applications`, `landbank summary` (headroom
per field; exit 1 near a ceiling).

Tankers: `tanker add`, `tanker list`, `tanker status` (refused with
open jobs), `tanker schedule` (sludge jobs name `--batch`, chemical
jobs name `--chemical`; a day's bookings may not exceed capacity and
windows may not overlap), `tanker jobs`, `tanker transition`
(completion requires `--actual-volume-m3`), `tanker day-plan`,
`tanker summary` (exit 1 with overdue planned jobs).

Process control: `spc chart` (Shewhart rules; `--against-baseline`
judges against the frozen baseline; exit 1 out of control),
`spc baseline-set`, `spc baselines`, `spc capability` (exit 1 when
Cpu is below 1.33).

Storm events: `storm add`, `storm list`, `storm show`,
`storm transition` (ending requires `--ended-at`), `storm report`
(spills and flow inside the storm window; exit 1 when it spilled or
exceeded design flow), `storm season` (exit 1 on dry-weather spills).

Reports: `report plant`, `report digest`, `report revenue`,
`report network`, `report rainfall` (dry/wet flow split, infiltration
uplift, rainfall-flow correlation; exit 1 when partial or over design
flow), `report overflow-rainfall` (overflow events classified wet, dry
or unknown by event-day rainfall, with antecedent rainfall; exit 1 on
dry-weather or unclassified events).

Run `settlepoint <command> --help` for the exact arguments of any command.

## Example session

```bash
settlepoint --db north.db --actor alice init
settlepoint --db north.db --actor alice plant add NORTH "North Works" --design-flow-m3d 42000
settlepoint --db north.db --actor alice unit add AER1 --plant NORTH "Aeration basin" --kind aeration_basin --capacity-m3d 30000
settlepoint --db north.db --actor alice permit add PER1 --plant NORTH --authority "Environment Agency" --issued-on 2026-01-01 --expires-on 2030-12-31
settlepoint --db north.db --actor alice permit limit-add PER1 bod5 25 mg/L
settlepoint --db north.db --actor alice sample add S1 --plant NORTH --point effluent --sampled-at 2026-03-01T08:00:00Z --sampler sam
settlepoint --db north.db --actor alice sample result-add S1 bod5 12 mg/L
settlepoint --db north.db compliance --plant NORTH
settlepoint --db north.db --json report plant --plant NORTH
```

Sewer network, sludge and energy in the same session:

```bash
settlepoint --db north.db --actor alice catchment add NE --plant NORTH "North East" --area-ha 125.5 --population-equivalent 42000
settlepoint --db north.db --actor alice manhole add MH1 --catchment NE --depth-m 3.2 --cover-level-m 52.4 --invert-level-m 49.2
settlepoint --db north.db --actor alice manhole add MH2 --catchment NE --depth-m 3.4 --cover-level-m 51.8 --invert-level-m 48.4
settlepoint --db north.db --actor alice pipe add P1 --upstream MH1 --downstream MH2 --diameter-mm 300 --length-m 80 --material clay
settlepoint --db north.db --actor alice inspection add I1 --pipe P1 --inspected-on 2026-03-01 --method cctv --condition-grade 2 --inspector sam
settlepoint --db north.db --actor alice sludge add SB1 --plant NORTH --produced-on 2026-03-01 --wet-tonnes 40 --dry-solids-pct 25
settlepoint --db north.db --actor alice energy meter-add ELEC1 --plant NORTH "Main incomer" --kind electricity --tariff 0.125
settlepoint --db north.db --actor alice energy record --meter ELEC1 2026-03-01 12000
settlepoint --db north.db --actor alice flow record --plant NORTH 2026-03-01 40000
settlepoint --db north.db energy summary --plant NORTH --since 2026-03-01 --until 2026-03-01
settlepoint --db north.db report network
settlepoint --db north.db health
```

Invoice lines are repeatable `--line 'description|quantity|unit-price'`
with the unit price in USD; fractional cents are refused:

```bash
settlepoint --db north.db --actor alice customer add ACME "Acme Foods"
settlepoint --db north.db --actor alice invoice create INV1 --customer ACME --period-start 2026-03-01 --period-end 2026-03-31 --line 'Trade effluent|1250.5|0.42' --line 'Fixed charge|1|99.00'
settlepoint --db north.db --actor alice invoice transition INV1 issued
```
