# Operations runbook

## Daily checks

```bash
settlepoint --db plant.db report digest
settlepoint --db plant.db health
```

The digest lists overdue work orders, assets due for service, chemicals
at or below reorder level, open critical incidents, permits expiring
within 90 days, open overflow events, blocked manholes, and pipes due
for inspection. It exits `1` when anything needs attention, so it can
gate a scheduled job or a shell prompt.

`health` verifies database integrity, foreign-key consistency and
schema currency, and reports table row counts. It exits `1` when
degraded — stop writes, take a backup copy of the file as-is, and
investigate before restoring anything over it.

## Sewer network

```bash
settlepoint --db plant.db report network
settlepoint --db plant.db inspection due
settlepoint --db plant.db overflow summary --catchment NE
```

Open overflows need a containment update the same day and a close-out
with end time and final volume estimate; the summary is the number
reported to the regulator, so keep volumes honest rather than round.
Grade 4–5 pipes from `inspection condition` should have a work order
or a rehabilitation date before their next due date.

## Sludge and energy

```bash
settlepoint --db plant.db sludge summary --plant NORTH
settlepoint --db plant.db energy summary --plant NORTH --since 2026-03-01 --until 2026-03-31
```

Watch cost per dry tonne by disposal route, and electricity intensity
(kWh/m3). An energy summary that exits `1` is partial: flow days are
missing for the period, so backfill `flow record` before quoting the
intensity.

## Compliance reporting

```bash
settlepoint --db plant.db compliance --plant NORTH --since 2026-03-01T00:00:00Z --until 2026-03-31T23:59:59Z
settlepoint --db plant.db removal --plant NORTH --parameter bod5
```

Violations and unassessed results both exit `1`. An unassessed result
means no active permit limit covers that parameter — add the limit or
check the permit dates before reporting compliance.

## Backup and restore

```bash
settlepoint --db plant.db backup backups/plant-2026-03-01.db
settlepoint --db plant.db restore backups/plant-2026-03-01.db
```

Backups use the SQLite backup API (consistent under WAL), are created
`0600`, and are integrity-checked before the command reports success.
Restore validates the source is a Settlepoint database before
replacing the target. Keep backups off the same disk as the live
database.

## Export and import

```bash
settlepoint --db plant.db export bundle.json
settlepoint --db other.db --actor alice import bundle.json
```

Import is partial by design: rows that fail validation or constraints
are listed in the result and the command exits `1`; valid rows still
land. Unknown tables and unknown fields are refused outright.

## Logging

Logs are structured JSON on stderr; stdout stays clean for `--json`
pipelines. Raise verbosity per run or per environment:

```bash
settlepoint --db plant.db --log-level INFO report digest
SETTLEPOINT_LOG_LEVEL=DEBUG SETTLEPOINT_LOG_FORMAT=text settlepoint --db plant.db health
```

Each command logs start/finish at INFO with handler, exit code and
duration; failures log at WARNING with the stable error code.

## Running in Docker

```bash
docker build -t settlepoint .
docker run --rm -v settlepoint-data:/data settlepoint --actor alice init
docker run --rm -v settlepoint-data:/data settlepoint health
docker compose run --rm settlepoint report digest
```

The image runs as a non-root user, stores the database on the `/data`
volume (`SETTLEPOINT_DB=/data/settlepoint.db`), and healthchecks with
`settlepoint health`. Back up the volume, not the container.

## When something looks wrong

- `actor_required` — a mutation was attempted without `--actor`.
- `insufficient_stock` — a dose exceeded the recorded balance;
  reconcile with `stock movements` before adjusting.
- `conflict` on shifts — overlap or less than 8 hours rest; check
  `shift list --operator CODE`.
- `conflict` on a pipe — downstream invert is not below upstream, the
  manholes are in different catchments, or they are already connected.
- `invalid_input` on a manhole — recorded depth disagrees with cover
  and invert levels; re-survey rather than forcing the numbers.
- Database locked — another Settlepoint process holds the write lock;
  retry after it finishes. Do not delete `-wal` files by hand.
