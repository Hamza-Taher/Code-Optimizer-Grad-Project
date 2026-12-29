"""kinds.py - turn the Strategist's test types into Test Writer instructions.

The Strategist says what to cover (unit / edge / error / security).
The Writer spec says what KIND of test to write (characterization / property / spec).
This file is the bridge, and it is deterministic (no LLM).
"""
from __future__ import annotations

import ast
import textwrap

from pydantic import BaseModel, Field

from test_strategist.models import PlanItem
from test_strategist.signals import called_names, sensitivity_score

CHARACTERIZATION = "characterization"   # default: record current behaviour
PROPERTY = "property"                   # Hypothesis, only for pure functions
SPEC = "spec"                           # from the docstring; flagged, weighted lower

# One instruction per Strategist test type. Every one is a characterization test:
# the expected value is recorded from a real run, never guessed by the model.
_HINTS = {
    "unit": "Typical valid inputs; record the real output as the assertion.",
    "edge": "Boundary values (empty, zero, None where allowed, max/min) and every missing branch listed below.",
    "error": "Invalid input; assert only the exception TYPE with pytest.raises, not the message.",
    "security": "Mock the dangerous call (subprocess, network, file delete) and assert it is made with the expected arguments.",
}

_NONDETERMINISTIC = {"now", "today", "time", "monotonic", "random", "randint", "choice", "uuid4", "sleep", "urandom"}


class WriterTask(BaseModel):
    kind: str
    instructions: list[str] = Field(default_factory=list)
    flagged: bool = False      # True for spec tests: the model may be wrong


def _function_node(source: str):
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node
    return None


def is_pure(source: str) -> bool:
    """Returns a value, takes input, touches no I/O, state or randomness (a good Hypothesis target)."""
    node = _function_node(source)
    if node is None or sensitivity_score(source) > 0:
        return False
    params = [a.arg for a in node.args.args + node.args.kwonlyargs if a.arg not in ("self", "cls")]
    if not params or called_names(source) & _NONDETERMINISTIC:
        return False
    has_return = False
    for sub in ast.walk(node):
        if isinstance(sub, (ast.Global, ast.Nonlocal, ast.Yield, ast.YieldFrom, ast.Await)):
            return False
        if isinstance(sub, ast.Return) and sub.value is not None:
            has_return = True
        targets = []
        if isinstance(sub, ast.Assign):
            targets = sub.targets
        elif isinstance(sub, (ast.AugAssign, ast.AnnAssign)):
            targets = [sub.target]
        for t in targets:
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                return False
    return has_return


def plan_tasks(item: PlanItem, include_spec: bool = False) -> list[WriterTask]:
    """Ordered Writer tasks for one plan item. Always starts with characterization."""
    hints = [_HINTS[t] for t in item.test_types if t in _HINTS] or [_HINTS["unit"]]
    if item.missing_branches:
        hints.append("Uncovered branches to reach: " + ", ".join(item.missing_branches))
    tasks = [WriterTask(kind=CHARACTERIZATION, instructions=hints)]

    if is_pure(item.source):
        tasks.append(WriterTask(
            kind=PROPERTY,
            instructions=["Hypothesis property: never raises on valid input, plus a round trip or "
                          "idempotence if the function's name or docstring suggests one."]))

    node = _function_node(item.source)
    if include_spec and node is not None and ast.get_docstring(node):
        tasks.append(WriterTask(
            kind=SPEC, flagged=True,
            instructions=["Derive expectations from the docstring and type hints only. "
                          "Mark the test as spec-derived: the docstring may be wrong."]))
    return tasks
