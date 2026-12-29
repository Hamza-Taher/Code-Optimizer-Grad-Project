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


# ---------------------------------------------------------------------------
# Branch-aware coverage (added for the Test Writer handover)
# ---------------------------------------------------------------------------
# `coverage run --branch` + `coverage json` adds "executed_branches" and
# "missing_branches" to every file. Without --branch those keys do not exist,
# so a hand-made or old coverage.json keeps the old line-based behaviour.

def has_branch_data(file_cov: dict) -> bool:
    return "executed_branches" in file_cov


def branch_uncovered_score(source: str, lineno: int, file_cov: dict) -> float:
    """Share (0..1) of a function's branches that no test took.

    Falls back to the line-based score when the function has no branches.
    """
    body = _statement_lines(source, lineno)
    body.discard(lineno)
    executed = [b for b in file_cov.get("executed_branches", []) if b[0] in body]
    missing = [b for b in file_cov.get("missing_branches", []) if b[0] in body]
    total = len(executed) + len(missing)
    if total == 0:
        return uncovered_score(source, lineno, file_cov)
    return len(missing) / total


def uncovered_for(source: str, lineno: int, file_cov: dict) -> float:
    """The `uncovered` signal: branch-based when coverage has branch data, else line-based."""
    if not file_cov:
        return 1.0
    if has_branch_data(file_cov):
        return branch_uncovered_score(source, lineno, file_cov)
    return uncovered_score(source, lineno, file_cov)


def missing_line_numbers(source: str, lineno: int, file_cov: dict) -> list[int]:
    """Absolute line numbers inside this function that no test executed (sorted)."""
    body = _statement_lines(source, lineno)
    body.discard(lineno)
    return sorted(body & set(file_cov.get("missing_lines", [])))
