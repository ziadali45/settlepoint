# Architecture

Settlepoint is a single-package Python CLI over one SQLite database. There
are no runtime dependencies beyond the standard library.

## Layers

1. **Declarations** (`specs.py`, `errors.py`) — enumerations, limits, and
   parsers that turn raw input into checked values. Typed errors carry
   stable codes. Nothing here touches the database.
2. **Store** (`store.py`) — schema, append-only migrations, transactions
   (`BEGIN IMMEDIATE`; nested calls join the outer transaction), savepoints,
   the audit trail, and the closed allowlist for code-keyed tables. Values
   are always bound parameters; identifiers only come from that allowlist.
3. **Domain** (`plants`, `assets`, `compliance`, `chemicals`,
   `maintenance`, `people`, `billing`, `reports`, `transfer`) — the rules:
   state machines, permit evaluation, stock that never goes negative,
   shift overlap and rest rules, exact-cent billing. Aggregations are
   set-based SQL, not whole-table loads.
4. **CLI** (`cli.py`) — parse, call the domain, format. Renderers format
   only; derivations live in the domain layer.

## Data model

Plants own process units, assets, permits, samples, stock, work orders,
incidents, shifts and flow readings. Permit limits are per parameter and
averaging period; lab results are checked against the limits of permits
active on the sampling date, and results with no matching limit are
reported as unassessed rather than compliant. Chemical movements are an
append-only ledger behind the stock balance. Invoices store exact integer
cents; line amounts round half-up from quantity × unit price.

## Transactions and audit

Every multi-row write runs in one transaction, and check-then-write rules
re-read inside the write lock. Imports run in one transaction with a
savepoint per row, so bad rows are reported while good rows land. Every
mutation requires a non-blank actor and writes an audit row in the same
transaction.

## Exit codes

`0` answered, `1` negative or partial answer, `2` unusable input or
environment. Partial answers are never reported as success.
