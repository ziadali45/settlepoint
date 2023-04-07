"""The duplication gate measures statements, not formatter fragments."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType


def _load_tool() -> ModuleType:
    path = Path(__file__).resolve().parent.parent / "tools" / "check_duplication.py"
    spec = importlib.util.spec_from_file_location("check_duplication", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


def _lines(*texts: str) -> list[tuple[Path, int, str]]:
    return [(Path("a.py"), number, text) for number, text in enumerate(texts, 1)]


def test_fragments_are_trivial_but_statements_are_not() -> None:
    for fragment in ("),", '"--plant",', "store,", "ACTOR,", "return x"):
        assert tool._TRIVIAL.match(fragment), fragment
    for statement in ("actor = require_actor(actor)", 'cmd.add_argument("code")'):
        assert not tool._TRIVIAL.match(statement), statement


def test_filtered_pct_ignores_fragments() -> None:
    lines = _lines("x = compute(a)", '"--plant",', '"--plant",', "y = compute(b)")
    assert tool.duplicate_pct(lines, filtered=True) == 0.0
    assert tool.duplicate_pct(lines, filtered=False) == 25.0


def test_repeated_blocks_need_real_statements() -> None:
    block = [f"value_{i} = transform_{i}(source)" for i in range(6)]
    assert tool.repeated_blocks(_lines(*block, *block)) == 1
    fragments = ['"--plant",', "store,", "capsys,", '"NORTH",', "),", "db,"]
    assert tool.repeated_blocks(_lines(*fragments, *fragments)) == 0
