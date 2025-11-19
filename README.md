# Settlepoint

Settlepoint is a command-line operations system for wastewater treatment
plants and sewer networks. It tracks treatment plants and process
units, equipment assets, discharge permits and laboratory compliance,
chemical dosing and stock, maintenance work orders, incidents,
operator shifts, flow readings, customer billing, sewer catchments,
manholes, pipe segments, inspections, overflow (CSO) events, sludge
batches and disposal, and energy metering with kWh/m3 intensity — in
a single local SQLite database, with an audit trail for every change.
It also covers rainfall/infiltration analysis, trade-effluent
consents, sampling schedules and chain-of-custody, asset depreciation
and replacement forecasting, permit renewals, operator
certifications, sludge transfer manifests, dated energy tariffs,
flow-proportional dosing checks, drought low-flow stage
management, CSO spill-risk forecasting with verification against
overflow events, actor roles with permission enforcement, and
CSV dataset exports.

Depth areas include pump-station energy optimisation and chemical
supply resilience, odour dispersion screening, trade-effluent risk
scoring and strength-based charging with sampling campaigns,
adjustment notes and estimated-versus-actual reconciliation, asset
resilience and climate adaptation planning, sewer CCTV defect
coding, laboratory capacity planning and analytical method
validation, storm overflow compliance returns with frozen
snapshots and dry-spill investigations, energy and carbon
accounting with a versioned emission-factor registry, annual
budgets, abatement projects and a frozen monthly ledger, sludge
logistics optimisation across storage, haul fleet and disposal
outlets, and sewer sediment survey campaigns with cleansing
prioritisation alongside disinfection byproduct (THM/HAA)
monitoring against stated limits.

Every report states the basis of its figures — the factors,
weights, limits and windows it used — and partial answers are
flagged as partial with exit code 1 rather than presented as
complete. Money is integer USD cents throughout; measured
quantities price through exact decimal arithmetic, rounded
half-up once per priced quantity.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install .  # runtime has no third-party dependencies;
# the pinned dev toolchain is requirements-dev.lock (see CONTRIBUTING.md)
settlepoint --db plant.db --actor alice init
settlepoint --db plant.db --actor alice plant add NORTH "North Works" --design-flow-m3d 42000
settlepoint --db plant.db plant list
settlepoint --db plant.db --json plant list
settlepoint --db plant.db health
```

Every command accepts `--db PATH` (default `$SETTLEPOINT_DB` or
`settlepoint.db`), `--json` for machine-readable output, and
`--log-level` for structured JSON logs on stderr. Mutations require
`--actor NAME` so the audit trail always names who made a change.
See `.env.example` for environment configuration.

Run the test suite with `python -m pytest` (see CONTRIBUTING.md for
the full check list: ruff, mypy strict, duplication gate, pip-audit).

## Data and safety

State lives in one SQLite file created with `0600` permissions.
Schema migrations are append-only and applied in order, so an
older database upgrades in place; `export`/`import` move the full
dataset as JSON (one transaction, a savepoint per row, partial
imports reported explicitly), `export-csv` writes named datasets
for spreadsheets and regulators, and `backup`/`restore` copy the
database file itself. Every mutation is audited in the same
transaction as the change. Assigning the first admin role turns
permission enforcement on: viewers read, operators write,
supervisors approve and sign off, admins restore and manage
roles. The actor name is attribution, not authentication — see
[Security](docs/security.md) for the trust model before exposing
the database to anyone you do not trust with shell access.

## Docker

```bash
docker build -t settlepoint .
docker run --rm -v settlepoint-data:/data settlepoint --actor alice init
docker run --rm -v settlepoint-data:/data settlepoint report digest
# or: docker compose run --rm settlepoint report digest
```

The image runs as a non-root user with the database on a `/data`
volume and a `settlepoint health` healthcheck.

## Exit codes

| Code | Meaning |
| ---- | ------- |
| 0 | Answered / completed |
| 1 | Negative or partial answer (for example permit violations found) |
| 2 | Unusable input or environment |

## Documentation

- [Architecture](docs/architecture.md)
- [Command reference](docs/commands.md)
- [Operations runbook](docs/runbook.md)
- [Security](docs/security.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Licence

MIT — see [LICENSE](LICENSE).
