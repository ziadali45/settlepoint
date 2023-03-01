"""Text renderer shape: nested dicts, lists, and empty payloads."""

from __future__ import annotations

from settlepoint.cli_render import render_text


def test_render_flat_dict() -> None:
    assert render_text({"code": "NORTH", "flow": 42000}) == "code: NORTH\nflow: 42000"


def test_render_nested_dict_and_list() -> None:
    payload = {"plant": {"code": "NORTH"}, "alerts": [{"code": "A1"}, {"code": "A2"}]}
    assert render_text(payload) == "plant:\n  code: NORTH\nalerts:\n  code: A1\n  code: A2"


def test_render_empty_containers() -> None:
    assert render_text({}) == "(empty)"
    assert render_text([]) == "(none)"
    assert render_text({"alerts": []}) == "alerts: (none)"


def test_render_scalar_and_none_values() -> None:
    assert render_text("ok") == "ok"
    assert render_text({"closed_at": None}) == "closed_at: None"
