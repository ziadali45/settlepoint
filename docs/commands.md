# Command reference

Global options come before the command:

```bash
settlepoint --db PATH --actor NAME [--json] <command> ...
```

- `--db` — SQLite database path (default `settlepoint.db`), created `0600`.
- `--actor` — required for every mutation; recorded in the audit trail.
- `--json` — emit one JSON document instead of text.

Exit codes: `0` answered, `1` negative or partial answer (permit
violations, overdue work, reorder alerts, partial import, missing flow
days, unrostered coverage), `2` unusable input or environment. Errors carry
a stable code (`invalid_input`, `not_found`, `duplicate`, `conflict`,
`invalid_transition`, `insufficient_stock`, `actor_required`).

## Commands

Setup and data movement: `init`, `version`, `health`, `export`, `import`, `backup`,
`restore`, `audit`.

Plants and process units: `plant add`, `plant list`, `plant show`,
`plant status`, `plant capacity`, `unit add`, `unit list`, `unit status`.

Sewer network: `catchment add`, `catchment list`, `catchment show`,
`catchment status`, `manhole add`, `manhole list`, `manhole show`,
`manhole status`, `pipe add`, `pipe list`, `pipe show`, `pipe status`,
`inspection add`, `inspection list`, `inspection due`,
`inspection condition`, `overflow add`, `overflow list`,
`overflow transition`, `overflow summary`.

Assets: `asset add`, `asset list`, `asset show`, `asset status`,
`asset service`, `asset service-due`.

Permits and laboratory: `permit add`, `permit list`, `permit status`,
`permit limit-add`, `permit limits`, `sample add`, `sample list`,
`sample result-add`, `sample results`, `compliance`, `removal`.

Chemicals and stock: `chemical add`, `chemical list`, `stock receive`,
`stock dose`, `stock adjust`, `stock list`, `stock reorder`,
`stock movements`.

Sludge: `sludge add`, `sludge list`, `sludge show`, `sludge transition`,
`sludge summary`.

Energy: `energy meter-add`, `energy meter-list`, `energy record`,
`energy readings`, `energy summary`.

Maintenance and incidents: `work-order add`, `work-order list`,
`work-order transition`, `work-order overdue`, `incident add`,
`incident list`, `incident transition`.

People: `operator add`, `operator list`, `operator activate`,
`operator deactivate`, `shift add`, `shift list`, `shift coverage`.

Flow and billing: `flow record`, `flow list`, `flow summary`,
`customer add`, `customer list`, `invoice create`, `invoice list`,
`invoice show`, `invoice transition`.

Reports: `report plant`, `report digest`, `report revenue`,
`report network`.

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

Invoice lines are repeatable `--line 'description|quantity|unit-price'`
with the unit price in USD; fractional cents are refused:

```bash
settlepoint --db north.db --actor alice customer add ACME "Acme Foods"
settlepoint --db north.db --actor alice invoice create INV1 --customer ACME --period-start 2026-03-01 --period-end 2026-03-31 --line 'Trade effluent|1250.5|0.42' --line 'Fixed charge|1|99.00'
settlepoint --db north.db --actor alice invoice transition INV1 issued
```
