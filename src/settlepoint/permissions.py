"""Actor roles and write permissions.

The actor name is attribution, not authentication (see SECURITY.md):
anyone with shell access can pass any ``--actor``. Roles therefore
guard against accidents and casual misuse inside a trusted team, not
against a hostile local user. Until the first role is assigned the
database is in open bootstrap mode; assigning the first admin turns
enforcement on, and from then on unassigned actors can do nothing.

The handler classification tables live in ``permissions_handlers``;
this module owns the role logic that reads them.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from settlepoint import specs
from settlepoint.errors import DomainError, conflict, invalid
from settlepoint.permissions_handlers import ADMIN_HANDLERS, READ_HANDLERS, SUPERVISOR_HANDLERS
from settlepoint.store import Store, require_actor

ROLE_RANK = {"viewer": 0, "operator": 1, "supervisor": 2, "admin": 3}


def required_role(handler: str) -> str:
    if handler in READ_HANDLERS:
        return "viewer"
    if handler in SUPERVISOR_HANDLERS:
        return "supervisor"
    if handler in ADMIN_HANDLERS:
        return "admin"
    return "operator"


def role_of(store: Store, actor: str | None) -> str | None:
    if not actor or not actor.strip():
        return None
    row = store.query_one("SELECT role FROM actor_roles WHERE actor = ?", (actor.strip(),))
    return str(row["role"]) if row else None


def enforcement_on(store: Store) -> bool:
    row = store.query_one_required("SELECT COUNT(*) AS n FROM actor_roles")
    return int(row["n"]) > 0


def authorize(store: Store, handler: str, actor: str | None) -> None:
    """Raise a typed permission error when the actor may not run handler."""
    if not enforcement_on(store):
        return
    role = role_of(store, actor)
    needed = required_role(handler)
    if role is None:
        raise DomainError(
            "permission_denied", f"actor {actor!r} has no assigned role; {needed} required"
        )
    if ROLE_RANK[role] < ROLE_RANK[needed]:
        raise DomainError(
            "permission_denied", f"actor {actor!r} is {role}; {needed} required for {handler}"
        )


def authorize_restore_source(source: str | Path, actor: str | None) -> None:
    """Check the actor's role inside a backup being restored to a new path.

    Read-only: the backup file is never migrated or modified. A backup
    with no assigned roles is in bootstrap mode, like a fresh database.
    A backup whose roles cannot be read is refused outright: failing
    open here would let a damaged roles table bypass authorisation.
    """
    path = Path(source)
    if not path.is_file():
        return  # restore_database reports the missing file
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "actor_roles" not in tables:
            return
        rows = conn.execute("SELECT actor, role FROM actor_roles").fetchall()
    except sqlite3.Error as exc:
        raise DomainError(
            "permission_denied", "backup roles could not be verified; restore refused"
        ) from exc
    finally:
        conn.close()
    if not rows:
        return
    roles = {str(name): str(role) for name, role in rows}
    role = roles.get(actor or "")
    needed = required_role("restore")
    if role is None or ROLE_RANK.get(role, -1) < ROLE_RANK[needed]:
        raise DomainError(
            "permission_denied", f"actor {actor!r} may not restore this backup; {needed} required"
        )


def _require_admin(store: Store, actor: str) -> None:
    if enforcement_on(store) and role_of(store, actor) != "admin":
        raise DomainError("permission_denied", f"actor {actor!r} is not an admin")


def set_role(store: Store, actor: str | None, target_actor: str, role: str) -> dict[str, Any]:
    """Assign a role; the first assignment must create an admin."""
    actor = require_actor(actor)
    target = specs.require_text(target_actor, "actor", max_length=200)
    role = specs.require_choice(role, specs.ACTOR_ROLES, "role")
    with store.transaction():
        _require_admin(store, actor)
        if not enforcement_on(store) and role != "admin":
            raise invalid("role", "the first assigned role must be admin")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO actor_roles (actor, role, created_at, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (actor) DO UPDATE SET role = excluded.role,"
            " updated_at = excluded.updated_at",
            (target, role, now, now),
        )
        store.audit(actor, "role_set", "actor", target, role)
    return {"actor": target, "role": role}


def remove_role(store: Store, actor: str | None, target_actor: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_text(target_actor, "actor", max_length=200)
    with store.transaction():
        _require_admin(store, actor)
        existing = role_of(store, target)
        if existing is None:
            raise invalid("actor", f"{target!r} has no assigned role")
        if existing == "admin":
            admins = store.query_one_required(
                "SELECT COUNT(*) AS n FROM actor_roles WHERE role = 'admin'"
            )
            if int(admins["n"]) <= 1:
                raise conflict("cannot remove the last admin")
        store.execute("DELETE FROM actor_roles WHERE actor = ?", (target,))
        store.audit(actor, "role_remove", "actor", target, existing)
    return {"actor": target, "removed_role": existing}


def list_roles(store: Store) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT actor, role, created_at, updated_at FROM actor_roles ORDER BY actor"
    )
