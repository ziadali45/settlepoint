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

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install .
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
