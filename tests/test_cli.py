"""End-to-end CLI behaviour: text, JSON, and the exit-code contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint.cli import HANDLERS, build_parser, leaf_commands, main


@pytest.fixture()
def db(tmp_path: Path) -> str:
    return str(tmp_path / "cli.db")


def run(db: str, *args: str, actor: str | None = "alice") -> int:
    argv = ["--db", db]
    if actor is not None:
        argv += ["--actor", actor]
    return main([*argv, *args])


def run_json(
    db: str, capsys: pytest.CaptureFixture[str], *args: str, actor: str | None = "alice"
) -> tuple[int, object]:
    code = run(db, "--json", *args, actor=actor)
    return code, json.loads(capsys.readouterr().out)


def test_init_and_version(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = run_json(db, capsys, "init")
    assert code == 0
    assert payload["integrity"] == "ok"  # type: ignore[index]
    code, payload = run_json(db, capsys, "version")
    assert code == 0
    assert payload["version"]  # type: ignore[index]


def test_plant_round_trip_text_and_json(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(db, "plant", "add", "NORTH", "North Works", "--design-flow-m3d", "42000") == 0
    capsys.readouterr()
    code, payload = run_json(db, capsys, "plant", "list", actor=None)
    assert code == 0
    assert payload[0]["code"] == "NORTH"  # type: ignore[index]
    assert run(db, "plant", "show", "NORTH", actor=None) == 0
    assert "North Works" in capsys.readouterr().out


def test_mutation_without_actor_is_exit_2(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    code = run(db, "plant", "add", "NORTH", "North", "--design-flow-m3d", "100", actor=None)
    assert code == 2
    assert "actor_required" in capsys.readouterr().err


def test_unknown_entity_is_exit_2_json(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = run_json(db, capsys, "plant", "show", "GHOST", actor=None)
    assert code == 2
    assert payload["error"] == "not_found"  # type: ignore[index]


def test_compliance_violation_is_exit_1(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "plant", "add", "NORTH", "North", "--design-flow-m3d", "42000")
    run(
        db,
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    run(db, "permit", "limit-add", "PER1", "bod5", "25", "mg/L")
    run(
        db,
        "sample",
        "add",
        "S1",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-01T08:00:00Z",
        "--sampler",
        "sam",
    )
    run(db, "sample", "result-add", "S1", "bod5", "40", "mg/L")
    capsys.readouterr()
    code, payload = run_json(db, capsys, "compliance", "--plant", "NORTH", actor=None)
    assert code == 1
    assert payload["violation_count"] == 1  # type: ignore[index]


def _invoice_args(code: str, *lines: str) -> tuple[str, ...]:
    args = [
        "invoice",
        "create",
        code,
        "--customer",
        "ACME",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
    ]
    for line in lines:
        args += ["--line", line]
    return tuple(args)


def test_invoice_via_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(db, "customer", "add", "ACME", "Acme Foods")
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        *_invoice_args("INV1", "Trade effluent|100|0.42", "Fixed|1|99.00"),
    )
    assert code == 0
    assert payload["total_cents"] == 4200 + 9900  # type: ignore[index]
    # Fractional cents in a line price are refused.
    assert run(db, *_invoice_args("INV2", "X|1|0.001")) == 2


def test_export_import_backup_restore_via_cli(
    db: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(db, "plant", "add", "NORTH", "North", "--design-flow-m3d", "42000")
    bundle = str(tmp_path / "bundle.json")
    backup = str(tmp_path / "backup.db")
    assert run(db, "export", bundle, actor=None) == 0
    assert run(db, "backup", backup, actor=None) == 0
    capsys.readouterr()
    other = str(tmp_path / "other.db")
    assert run(other, "import", bundle) == 0
    restored = str(tmp_path / "restored.db")
    assert run(restored, "restore", backup, actor=None) == 0
    capsys.readouterr()
    code, payload = run_json(restored, capsys, "plant", "list", actor=None)
    assert code == 0
    assert payload[0]["code"] == "NORTH"  # type: ignore[index]


def test_leaf_command_count() -> None:
    commands = leaf_commands(build_parser())
    assert len(commands) >= 50
    assert "plant add" in commands
    assert "invoice create" in commands
    assert len(commands) == len(set(commands))


def test_every_leaf_command_has_a_handler() -> None:
    parser = build_parser()
    handler_names: set[str] = set()

    def walk(current: object) -> None:
        for action in getattr(current, "_actions", []):
            choices = getattr(action, "choices", None)
            if isinstance(choices, dict):
                for sub_parser in choices.values():
                    handler = sub_parser.get_default("handler")
                    if handler:
                        handler_names.add(str(handler))
                    walk(sub_parser)

    walk(parser)
    assert handler_names == set(HANDLERS)


def test_db_path_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env_db = tmp_path / "from-env.db"
    monkeypatch.setenv("SETTLEPOINT_DB", str(env_db))
    assert main(["--actor", "alice", "init"]) == 0
    capsys.readouterr()
    assert env_db.exists()
    # An explicit --db wins over the environment.
    explicit = tmp_path / "explicit.db"
    assert main(["--db", str(explicit), "--actor", "alice", "init"]) == 0
    capsys.readouterr()
    assert explicit.exists()


def test_log_level_info_emits_json_to_stderr_only(
    db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--db", db, "--json", "--log-level", "info", "version"])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["version"]
    records = [json.loads(line) for line in captured.err.strip().splitlines()]
    assert [record["message"] for record in records] == ["command started", "command finished"]
    assert records[-1]["handler"] == "version"
    assert records[-1]["exit_code"] == 0
    assert records[-1]["duration_ms"] >= 0


def test_bad_log_env_is_exit_2(
    db: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SETTLEPOINT_LOG_LEVEL", "chatty")
    assert main(["--db", db, "version"]) == 2
    assert "SETTLEPOINT_LOG_LEVEL" in capsys.readouterr().err
