# Operations runbook

## Daily checks

```bash
settlepoint --db plant.db report digest
```

The digest lists overdue work orders, assets due for service, chemicals at
or below reorder level, open critical incidents, and permits expiring
within 90 days. It exits `1` when anything needs attention, so it can gate
a scheduled job or a shell prompt.

## Compliance reporting

```bash
settlepoint --db plant.db compliance --plant NORTH --since 2026-03-01T00:00:00Z --until 2026-03-31T23:59:59Z
settlepoint --db plant.db removal --plant NORTH --parameter bod5
```

Violations and unassessed results both exit `1`. An unassessed result means
no active permit limit covers that parameter — add the limit or check the
permit dates before reporting compliance.

## Backup and restore

```bash
settlepoint --db plant.db backup backups/plant-2026-03-01.db
settlepoint --db plant.db restore backups/plant-2026-03-01.db
```

Backups use the SQLite backup API (consistent under WAL), are created
`0600`, and are integrity-checked before the command reports success.
Restore validates the source is a Settlepoint database before replacing
the target. Keep backups off the same disk as the live database.

## Export and import

```bash
settlepoint --db plant.db export bundle.json
settlepoint --db other.db --actor alice import bundle.json
```

Import is partial by design: rows that fail validation or constraints are
listed in the result and the command exits `1`; valid rows still land.
Unknown tables and unknown fields are refused outright.

## When something looks wrong

- `actor_required` — a mutation was attempted without `--actor`.
- `insufficient_stock` — a dose exceeded the recorded balance; reconcile
  with `stock movements` before adjusting.
- `conflict` on shifts — overlap or less than 8 hours rest; check
  `shift list --operator CODE`.
- Database locked — another Settlepoint process holds the write lock;
  retry after it finishes. Do not delete `-wal` files by hand.
