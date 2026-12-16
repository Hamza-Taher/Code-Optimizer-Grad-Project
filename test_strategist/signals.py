"""signals.py - Phase 1, part 2: compute the 0..1 signals for each function."""
from __future__ import annotations

import ast
import textwrap

# A function with this many decision points (or more) gets complexity 1.0.
COMPLEXITY_CAP = 10


def complexity_score(source: str) -> float:
    """Normalized branch count of one function's source, between 0.0 and 1.0."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return 0.0
    points = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While,
                             ast.ExceptHandler, ast.IfExp, ast.With, ast.AsyncWith)):
            points += 1
        elif isinstance(node, ast.BoolOp):
            points += len(node.values) - 1
    return min(points / COMPLEXITY_CAP, 1.0)



# Calls that make a function risky to leave untested. Weights are placeholders to agree on with the team.
_SENSITIVE_NAMES = {"eval": 1.0, "exec": 1.0, "compile": 0.6, "open": 0.4, "input": 0.3}
_SENSITIVE_ATTRS = {
    "system": 1.0, "popen": 1.0, "run": 0.6, "call": 0.6, "check_output": 0.6,
    "urlopen": 0.7, "get": 0.2, "post": 0.4, "request": 0.5,
    "remove": 0.6, "unlink": 0.6, "rmtree": 0.8, "write_text": 0.4, "write_bytes": 0.4,
}


def sensitivity_score(source: str) -> float:
    """Highest risk weight among the calls in one function's source (0.0 to 1.0)."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return 0.0
    best = 0.0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            best = max(best, _SENSITIVE_NAMES.get(node.func.id, 0.0))
        elif isinstance(node.func, ast.Attribute):
            best = max(best, _SENSITIVE_ATTRS.get(node.func.attr, 0.0))
    return best



# A function called from this many places (or more) gets fan_in 1.0.
FAN_IN_CAP = 5


def called_names(source: str) -> set[str]:
    """Names of everything this function calls (plain names and attribute names)."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


def fan_in_scores(sources: dict[str, str]) -> dict[str, float]:
    """sources maps target -> source. Returns target -> fan_in between 0.0 and 1.0."""
    callers_of: dict[str, set[str]] = {}
    for target, source in sources.items():
        for name in called_names(source):
            callers_of.setdefault(name, set()).add(target)

    scores: dict[str, float] = {}
    for target in sources:
        short_name = target.split("::")[-1].split(".")[-1]
        callers = callers_of.get(short_name, set()) - {target}   # ignore self-calls
        scores[target] = min(len(callers) / FAN_IN_CAP, 1.0)
    return scores