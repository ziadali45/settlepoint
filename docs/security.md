# Security

## Model

Settlepoint is a local, single-file tool. The database file is the trust
boundary: it is created with `0600` permissions, as are backups and JSON
exports. Anyone who can read the file can read everything in it; protect it
with filesystem permissions and encrypted backups.

## Actor attribution

Every mutation requires a non-blank `--actor`, recorded in the audit trail
in the same transaction as the change. This is attribution, not
authentication: Settlepoint does not verify that the caller is who they
claim to be. Run it under an operating-system account whose access you
control, and treat the audit trail as an operational record rather than
proof of identity.

## Roles and permissions

Assigning the first role (`role set <actor> admin`) turns enforcement
on. From then on every command checks the actor's role: `viewer` may
read, `operator` may record operational data, `supervisor` may also
change permit/consent/plant status, transition invoices, and
export/import/backup, and `admin` may also restore and manage roles.
Unassigned actors are refused. Because the actor name is not
authenticated, roles guard against accidents and casual misuse inside
a trusted team; they do not stop a hostile local user, who could pass
an admin's name. The last admin cannot be removed.

## Input handling

- All SQL values are bound parameters. Table identifiers come only from a
  closed internal allowlist that raises a typed error otherwise.
- Invalid input fails loudly with a stable error code: unknown enum
  values, fractional cents, negative quantities, wrong parameter units,
  and unknown import fields are all refused, never clamped or skipped
  silently.
- Imports validate format, version, tables and fields before writing, and
  report partial results explicitly.
- Restore validates integrity and schema before replacing a database.

## Secrets

Settlepoint needs no credentials and reads no secrets from the
environment. The only environment variables are configuration
(`SETTLEPOINT_DB`, `SETTLEPOINT_LOG_LEVEL`, `SETTLEPOINT_LOG_FORMAT`;
see `.env.example`). Do not store credentials in free-text fields such
as notes or descriptions.

## Logging

Structured logs go to stderr and contain command names, exit codes,
error codes and durations — never argument values, actor names, or
database contents. Keep log files under the same access controls as
the database anyway: operational patterns are sensitive.

## Container

The Docker image runs as a non-root user, contains no credentials,
and expects the database on a mounted `/data` volume. Protect the
volume with the same care as the database file itself, and back it up
off-host.
