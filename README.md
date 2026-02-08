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

## Installation

Settlepoint requires Python 3.10 or newer. Install it into a virtual
environment from a checkout:

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install .
```

That installs the `settlepoint` command and its three runtime
dependencies at the exact versions declared in `pyproject.toml`:
structlog (structured logging), sentry-sdk (optional error tracking)
and jsonschema (import-bundle validation). Their transitive
dependencies are pinned alongside them in `requirements-runtime.lock`
for reproducible installs; the development toolchain is pinned
separately in `requirements-dev.lock` (see
[Contributing](CONTRIBUTING.md)). Nothing else is required: state is a
single SQLite file, there is no server to run and no account to
create.

## Quick start

```bash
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

## Usage

Commands are grouped by area; `settlepoint --help` and each group's
`--help` list them, and the [command reference](docs/commands.md)
documents every command with runnable examples. The shape is
consistent: mutations take `--actor`, reads do not, and `--json`
switches any command to one machine-readable document on stdout.

```bash
# Record operational data
settlepoint --db plant.db --actor alice sample add S1 --plant NORTH \
    --point effluent --sampled-at 2026-03-01T08:00:00Z --sampler sam
settlepoint --db plant.db --actor alice flow record --plant NORTH 2026-03-01 38500

# Ask questions; exit code 1 means a negative or partial answer
settlepoint --db plant.db compliance --plant NORTH
settlepoint --db plant.db --json report plant --plant NORTH
settlepoint --db plant.db health

# Move data in and out
settlepoint --db plant.db --actor alice export bundle.json
settlepoint --db other.db --actor alice import bundle.json
settlepoint --db plant.db --actor alice backup plant-backup.db
```

Imports are validated before anything is written: the bundle must
match the declared JSON Schema for the export format (envelope,
`format_version`, table/row/cell shape), unknown tables and fields
are refused, and rows that fail individually are reported in a
partial result rather than silently skipped.

## Configuration

Configuration comes from the environment, documented in
`.env.example`; command-line options override it where they exist.

| Variable | Default | Meaning |
| -------- | ------- | ------- |
| `SETTLEPOINT_DB` | `settlepoint.db` | SQLite database path |
| `SETTLEPOINT_LOG_LEVEL` | `WARNING` | Log verbosity |
| `SETTLEPOINT_LOG_FORMAT` | `json` | `json` or `text` logs on stderr |
| `SETTLEPOINT_SENTRY_DSN` | unset | Enables Sentry error tracking |

Logs are structured JSON (one object per line, rendered through
structlog) with a stable field set — timestamp, level, logger,
message, and whitelisted fields such as handler, exit code and
duration — and never contain argument values or database contents.
Error tracking is off unless `SETTLEPOINT_SENTRY_DSN` is set; when
enabled, unhandled CLI exceptions are reported to that Sentry
project with stack-frame variables, source context and user info
withheld. See [Security](docs/security.md) before enabling it.

## Architecture

Settlepoint is a single Python package in layered modules: domain
modules hold the rules and reports for each operational area, a
store layer owns SQLite access, append-only schema migrations and
the audit trail, and thin CLI handlers parse arguments, call one
domain function and decide the exit code. Validation lives with the
domain declarations so the CLI, imports and tests share it. Every
multi-row write runs in one transaction, money is integer cents, and
reports state the basis of their figures. The full layering, data
model and transaction rules are in
[Architecture](docs/architecture.md).

## Operations

Day-to-day operation is covered by the
[operations runbook](docs/runbook.md): initialising a database,
backups and restore, export/import between sites, health checks,
log handling and upgrades. In short: keep the database file and its
backups under filesystem access controls (both are created `0600`),
run `settlepoint health` after upgrades and restores, and treat a
partial import or a degraded health result as an incident to
investigate, not a success to ignore. Schema migrations apply
automatically and in order when a newer version opens an older
database, so upgrading is installing the new version and running a
command; take a `backup` first if the database matters.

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
