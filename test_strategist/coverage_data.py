"""coverage_data.py - turn a coverage.json file into the `uncovered` signal."""
from __future__ import annotations

import ast
import json
import textwrap
from pathlib import Path


def load_coverage(path: str | Path) -> dict:
    """Read coverage.json. Returns {} if the file is missing or broken."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _statement_lines(source: str, start: int) -> set[int]:
    """Absolute line numbers of the statements inside one function's source."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return set()
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt):
            lines.add(node.lineno + start - 1)
    return lines


def uncovered_score(source: str, lineno: int, file_cov: dict) -> float:
    """Share (0..1) of a function's statements that no test executed."""
    if not file_cov:
        return 1.0   # no coverage data for this file: treat as fully uncovered
    body = _statement_lines(source, lineno)
    # the `def` line itself runs at import time, so skip it
    body.discard(lineno)
    if not body:
        return 0.0
    missing = set(file_cov.get("missing_lines", []))
    return len(body & missing) / len(body)


def missing_branch_labels(source: str, lineno: int, file_cov: dict) -> list[str]:
    """Human-readable missing branches that start inside this function."""
    body = _statement_lines(source, lineno)
    out = []
    for src, dst in file_cov.get("missing_branches", []):
        if src in body:
            out.append(f"line {src} -> {dst}")
    return out