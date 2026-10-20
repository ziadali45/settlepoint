"""Documentation must match the parser: every leaf command is documented,
and every documented example command runs against a fresh database."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from settlepoint.cli import build_parser, leaf_commands, main

ROOT = Path(__file__).resolve().parents[1]


def test_version_matches_pyproject() -> None:
    import settlepoint

    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"', pyproject, re.MULTILINE)
    assert match is not None
    assert settlepoint.__version__ == match.group(1)


def test_architecture_schema_version_matches_code() -> None:
    from settlepoint.schema import SCHEMA_VERSION

    architecture = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    match = re.search(r"`schema` \(currently version (\d+)\)", architecture)
    assert match is not None
    assert int(match.group(1)) == SCHEMA_VERSION


def test_every_leaf_command_documented() -> None:
    commands_doc = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    missing = [
        command for command in leaf_commands(build_parser()) if f"`{command}`" not in commands_doc
    ]
    assert missing == []


def test_readme_links_exist() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)]+)\)", readme):
        if target.startswith("http"):
            continue
        assert (ROOT / target).exists(), target


def test_dockerfile_is_locked_non_root_with_healthcheck() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "requirements-build.lock" in dockerfile
    assert "--no-build-isolation" in dockerfile
    assert "USER settlepoint" in dockerfile
    assert "USER root" not in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert '"settlepoint", "health"' in dockerfile
    assert 'VOLUME ["/data"]' in dockerfile


def test_env_example_matches_code_configuration() -> None:
    from settlepoint.error_tracking import ENV_SENTRY_DSN
    from settlepoint.logging_setup import ENV_DB, ENV_LOG_FORMAT, ENV_LOG_LEVEL

    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    documented = {
        line.split("=", 1)[0]
        for line in example.splitlines()
        if line and not line.startswith("#") and "=" in line
    }
    assert documented == {ENV_DB, ENV_LOG_LEVEL, ENV_LOG_FORMAT, ENV_SENTRY_DSN}


def test_build_lock_matches_pyproject() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    lock = (ROOT / "requirements-build.lock").read_text(encoding="utf-8")
    for line in lock.splitlines():
        if line and not line.startswith("#"):
            pkg = line.split("==")[0]
            assert pkg in pyproject, f"{pkg} not in pyproject.toml"


def test_architecture_doc_covers_every_module() -> None:
    architecture = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    modules = sorted(
        path.stem
        for path in (ROOT / "src" / "settlepoint").glob("*.py")
        if path.stem not in {"__init__", "__main__"}
    )
    missing = [module for module in modules if module not in architecture]
    assert missing == []


def test_global_options_documented() -> None:
    commands_doc = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    parser = build_parser()
    options = {
        option
        for action in parser._actions
        for option in action.option_strings
        if option.startswith("--")
    }
    missing = [option for option in sorted(options) if f"`{option}`" not in commands_doc]
    assert missing == []
    for env_var in ("SETTLEPOINT_DB", "SETTLEPOINT_LOG_LEVEL", "SETTLEPOINT_LOG_FORMAT"):
        assert env_var in commands_doc


def test_documented_examples_run(tmp_path: Path) -> None:
    commands_doc = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    examples = [
        line.strip()
        for line in commands_doc.splitlines()
        if line.strip().startswith("settlepoint --db north.db")
    ]
    assert len(examples) >= 10
    for example in examples:
        argv = shlex.split(example)[1:]
        # Point every example at the throwaway database directory.
        argv = [str(tmp_path / "north.db") if arg == "north.db" else arg for arg in argv]
        assert main(argv) == 0, example
