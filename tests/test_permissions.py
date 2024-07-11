"""Actor roles: bootstrap mode, enforcement, handler classification."""

from __future__ import annotations

from pathlib import Path

import pytest

from settlepoint import permissions
from settlepoint.cli import HANDLERS, main
from settlepoint.errors import DomainError
from settlepoint.store import Store


def test_restore_authorisation_fails_closed_on_unreadable_backup(tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"not a sqlite database at all")
    with pytest.raises(DomainError) as refused:
        permissions.authorize_restore_source(garbage, "alice")
    assert refused.value.code == "permission_denied"
    # A missing file is still restore_database's error to report.
    permissions.authorize_restore_source(tmp_path / "missing.db", "alice")


def test_every_handler_is_classified() -> None:
    classified = (
        permissions.READ_HANDLERS | permissions.SUPERVISOR_HANDLERS | permissions.ADMIN_HANDLERS
    )
    # Operator handlers are the remainder; classification sets must not
    # overlap and must not name handlers that do not exist.
    assert len(classified) == (
        len(permissions.READ_HANDLERS)
        + len(permissions.SUPERVISOR_HANDLERS)
        + len(permissions.ADMIN_HANDLERS)
    )
    assert classified <= set(HANDLERS) | {"role_list", "role_remove", "role_set"}
    assert permissions.required_role("plant_list") == "viewer"
    assert permissions.required_role("plant_add") == "operator"
    assert permissions.required_role("invoice_transition") == "supervisor"
    assert permissions.required_role("restore") == "admin"


def test_open_bootstrap_mode_allows_everything(store: Store) -> None:
    assert permissions.enforcement_on(store) is False
    permissions.authorize(store, "plant_add", "anyone")
    permissions.authorize(store, "restore", None)


def test_role_assignment_and_enforcement(store: Store) -> None:
    with pytest.raises(DomainError):
        permissions.set_role(store, "alice", "alice", "operator")
    permissions.set_role(store, "alice", "alice", "admin")
    permissions.set_role(store, "alice", "bob", "viewer")
    permissions.set_role(store, "alice", "carol", "operator")
    assert permissions.enforcement_on(store) is True
    permissions.authorize(store, "plant_list", "bob")
    with pytest.raises(DomainError) as exc:
        permissions.authorize(store, "plant_add", "bob")
    assert exc.value.code == "permission_denied"
    permissions.authorize(store, "plant_add", "carol")
    with pytest.raises(DomainError):
        permissions.authorize(store, "invoice_transition", "carol")
    with pytest.raises(DomainError):
        permissions.authorize(store, "plant_list", "mallory")
    with pytest.raises(DomainError):
        permissions.set_role(store, "carol", "mallory", "admin")
    assert [row["actor"] for row in permissions.list_roles(store)] == ["alice", "bob", "carol"]


def test_last_admin_cannot_be_removed(store: Store) -> None:
    permissions.set_role(store, "alice", "alice", "admin")
    with pytest.raises(DomainError) as exc:
        permissions.remove_role(store, "alice", "alice")
    assert exc.value.code == "conflict"
    permissions.set_role(store, "alice", "bob", "admin")
    removed = permissions.remove_role(store, "alice", "bob")
    assert removed["removed_role"] == "admin"


def test_cli_enforces_roles(tmp_path: Path) -> None:
    db = str(tmp_path / "cli.db")
    assert main(["--db", db, "--actor", "alice", "init"]) == 0
    assert main(["--db", db, "--actor", "alice", "role", "set", "alice", "admin"]) == 0
    assert main(["--db", db, "--actor", "alice", "role", "set", "bob", "viewer"]) == 0
    # Viewer may read but not write; unassigned actors may do nothing.
    assert main(["--db", db, "--actor", "bob", "plant", "list"]) == 0
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                "bob",
                "plant",
                "add",
                "NORTH",
                "North",
                "--design-flow-m3d",
                "1",
            ]
        )
        == 2
    )
    assert main(["--db", db, "--actor", "mallory", "plant", "list"]) == 2
    assert main(["--db", db, "--actor", "alice", "role", "list"]) == 0
