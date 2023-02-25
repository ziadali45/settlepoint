# Settlepoint

Settlepoint is a command-line operations system for wastewater treatment
plants and sewer networks. It tracks treatment plants and process units,
equipment assets, discharge permits and laboratory compliance, chemical
dosing and stock, maintenance work orders, incidents, operator shifts,
flow readings, and customer billing — in a single local SQLite database.

## Quick start

```bash
python -m pip install .
settlepoint --db plant.db --actor alice init
settlepoint --db plant.db --actor alice plant add NORTH "North Works" --design-flow-m3d 42000
settlepoint --db plant.db plant list
settlepoint --db plant.db --json plant list
```

Every command accepts `--db PATH` (default `settlepoint.db`), `--json` for
machine-readable output, and mutations require `--actor NAME` so the audit
trail always names who made a change.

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
