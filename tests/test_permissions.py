"""Actor roles: bootstrap mode, enforcement, handler classification."""

from __future__ import annotations

from settlepoint import permissions
from settlepoint.cli import HANDLERS
from settlepoint.store import Store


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
