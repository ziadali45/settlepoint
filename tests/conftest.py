"""Shared fixtures: a fresh database, a seeded plant, and CLI helpers."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from settlepoint import plants
from settlepoint.cli import main
from settlepoint.store import Store

ACTOR = "alice"


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    with Store(tmp_path / "test.db") as db:
        yield db


@pytest.fixture()
def plant(store: Store) -> dict[str, object]:
    return plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)


@pytest.fixture()
def db(tmp_path: Path) -> str:
    """A CLI database with plant NORTH already created."""
    path = str(tmp_path / "cli.db")
    assert main(["--db", path, "--actor", ACTOR, "init"]) == 0
    assert (
        main(
            [
                "--db",
                path,
                "--actor",
                ACTOR,
                "plant",
                "add",
                "NORTH",
                "North Works",
                "--design-flow-m3d",
                "42000",
            ]
        )
        == 0
    )
    return path


def run_json(db: str, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, object]:
    """Run one CLI command in JSON mode; return (exit code, payload)."""
    code = main(["--db", db, "--actor", ACTOR, "--json", *args])
    return code, json.loads(capsys.readouterr().out)


CliRunner = Callable[..., tuple[int, object]]


@pytest.fixture()
def cli(db: str, capsys: pytest.CaptureFixture[str]) -> CliRunner:
    """JSON CLI runner bound to the seeded database."""
    capsys.readouterr()

    def run(*args: str) -> tuple[int, object]:
        return run_json(db, capsys, *args)

    return run


@pytest.fixture()
def cli_ok(cli: CliRunner) -> Callable[..., object]:
    """Like ``cli`` but asserts success and returns only the payload."""

    def run(*args: str) -> object:
        code, payload = cli(*args)
        assert code == 0, payload
        return payload

    return run
