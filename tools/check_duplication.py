"""Measure duplicated lines and repeated blocks in Python sources.

Reports, over non-blank non-comment lines:
- exact duplicate-line percentage (raw, and filtered of trivial lines),
- repeated 6-line blocks over the filtered lines,
- near-duplicate function pairs (token-set Jaccard >= 0.80).

Trivial lines are imports, closing brackets, ``return``/``raise``
statements, and fragments of a larger logical line that the formatter
split across lines: punctuation alone, a lone string literal, or a lone
name. Those fragments are layout, not duplicated logic; a duplicated
statement still counts. The raw percentage is always reported alongside
the filtered one so the filter cannot hide growth.

Exits 1 when a ceiling passed on the command line is exceeded. Ceilings
ratchet down only; raise one only with a recorded reason in the changelog.
"""

from __future__ import annotations

import argparse
import ast
import itertools
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

_TRIVIAL = re.compile(
    r"^("
    r"import |from \S+ import|\)|\]|\}|else:|try:|except.*:|finally:|"
    r"return\b.*|raise\b.*|pass|\"\"\"|'''|@\w+|def \w+\(.*\).*:|class \w+.*:|"
    # Fragments of one logical line split by the formatter.
    r"[()\[\]{},]+|\"[^\"]*\",?|'[^']*',?|[\w.]+,"
    r")$"
)


def source_lines(root: Path) -> list[tuple[Path, int, str]]:
    lines: list[tuple[Path, int, str]] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = raw.strip()
            if text and not text.startswith("#"):
                lines.append((path, number, text))
    return lines


def duplicate_pct(lines: list[tuple[Path, int, str]], *, filtered: bool) -> float:
    selected = [text for _, _, text in lines if not filtered or not _TRIVIAL.match(text)]
    if not selected:
        return 0.0
    counts = Counter(selected)
    duplicated = sum(count - 1 for count in counts.values() if count > 1)
    return round(100.0 * duplicated / len(selected), 2)


def repeated_blocks(lines: list[tuple[Path, int, str]], size: int = 6) -> int:
    by_file: dict[Path, list[str]] = defaultdict(list)
    for path, _, text in lines:
        if not _TRIVIAL.match(text):
            by_file[path].append(text)
    blocks: Counter[tuple[str, ...]] = Counter()
    for texts in by_file.values():
        for index in range(len(texts) - size + 1):
            blocks[tuple(texts[index : index + size])] += 1
    return sum(1 for count in blocks.values() if count > 1)


def function_tokens(path: Path) -> list[tuple[str, frozenset[tuple[str, str]]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    functions: list[tuple[str, frozenset[tuple[str, str]]]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sequence = [
                child.id if isinstance(child, ast.Name) else type(child).__name__
                for child in ast.walk(node)
            ]
            # Bigrams of the node sequence: two functions that merely use the
            # same vocabulary score low; copied structure scores high.
            tokens = frozenset(itertools.pairwise(sequence))
            if len(sequence) >= 60:
                functions.append((f"{path.name}:{node.name}", tokens))
    return functions


def near_duplicate_pairs(root: Path, threshold: float = 0.80) -> list[tuple[str, str, float]]:
    functions: list[tuple[str, frozenset[tuple[str, str]]]] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" not in path.parts:
            functions.extend(function_tokens(path))
    pairs: list[tuple[str, str, float]] = []
    for i, (name_a, tokens_a) in enumerate(functions):
        for name_b, tokens_b in functions[i + 1 :]:
            union = tokens_a | tokens_b
            similarity = len(tokens_a & tokens_b) / len(union) if union else 0.0
            if similarity >= threshold:
                pairs.append((name_a, name_b, round(similarity, 3)))
    return sorted(pairs, key=lambda pair: -pair[2])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path)
    parser.add_argument("--max-filtered-pct", type=float, default=None)
    parser.add_argument("--max-blocks", type=int, default=None)
    args = parser.parse_args(argv)

    all_lines: list[tuple[Path, int, str]] = []
    for root in args.roots:
        all_lines.extend(source_lines(root))
    raw_pct = duplicate_pct(all_lines, filtered=False)
    filtered_pct = duplicate_pct(all_lines, filtered=True)
    blocks = sum(repeated_blocks(source_lines(root)) for root in args.roots)
    pairs: list[tuple[str, str, float]] = []
    for root in args.roots:
        pairs.extend(near_duplicate_pairs(root))

    print(f"non-blank non-comment lines: {len(all_lines)}")
    print(f"exact duplicate lines (raw): {raw_pct}%")
    print(f"exact duplicate lines (filtered): {filtered_pct}%")
    print(f"repeated 6-line blocks: {blocks}")
    print(f"near-duplicate function pairs >=0.80: {len(pairs)}")
    for name_a, name_b, similarity in pairs[:20]:
        print(f"  {similarity} {name_a} ~ {name_b}")

    failed = False
    if args.max_filtered_pct is not None and filtered_pct > args.max_filtered_pct:
        print(f"FAIL: filtered duplication {filtered_pct}% > {args.max_filtered_pct}%")
        failed = True
    if args.max_blocks is not None and blocks > args.max_blocks:
        print(f"FAIL: repeated blocks {blocks} > {args.max_blocks}")
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
