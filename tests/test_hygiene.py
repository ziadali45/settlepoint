"""Repository hygiene: no internal notes, secrets or build artifacts tracked."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    "JOURNAL.md",
    "PROGRESS.md",
    "TASKLIST.md",
    ".env",
}
FORBIDDEN_SUFFIXES = (".db", ".log", ".bak", ".swp", ".pyc")
FORBIDDEN_PARTS = {"__pycache__", ".venv", "htmlcov", "node_modules", ".git"}


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:  # exported tree without .git: scan the files
        return [
            str(path.relative_to(ROOT))
            for path in ROOT.rglob("*")
            if path.is_file() and ".git" not in path.parts
        ]
    return result.stdout.splitlines()


def test_no_internal_or_private_files_tracked() -> None:
    offenders = []
    for name in tracked_files():
        path = Path(name)
        if path.name in FORBIDDEN_NAMES:
            offenders.append(name)
        if name.endswith(FORBIDDEN_SUFFIXES):
            offenders.append(name)
        if FORBIDDEN_PARTS & set(path.parts):
            offenders.append(name)
        if path.name.startswith(".env.") and path.name != ".env.example":
            offenders.append(name)
    assert offenders == []


def test_gitignore_covers_required_patterns() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        "*.log",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        ".mypy_cache/",
        ".coverage",
        "htmlcov/",
        "dist/",
        "build/",
        "*.egg-info/",
        ".venv/",
        "node_modules/",
        ".DS_Store",
        "STATE.md",
        "TODO.md",
        "NOTES.md",
        "SCRATCH.md",
    ):
        assert pattern in gitignore, pattern


def test_no_assert_as_control_flow_in_source() -> None:
    # Asserts vanish under `python -O`; invariants raise typed errors.
    offenders = []
    for path in sorted((ROOT / "src" / "settlepoint").glob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("assert "):
                offenders.append(f"{path.name}:{number}")
    assert offenders == []
