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
