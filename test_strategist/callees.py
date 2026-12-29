"""callees.py - fill `callee_signatures`: what each function calls, as short signatures.

The Test Writer puts these in its prompt so the model knows how the helpers work
without receiving whole files. Like fan_in, matching is by name only, so it is
approximate: names that match many functions (get, run, ...) are skipped.
"""
from __future__ import annotations

import ast
import textwrap

from .models import FunctionInfo
from .signals import called_names

MAX_PER_FUNCTION = 8     # keep prompts small
MAX_AMBIGUOUS = 2        # a name matching more functions than this is skipped


def signature_of(source: str) -> str | None:
    """'def name(a, b=1) -> int' for one function's source, or None if it cannot be parsed."""
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            sig = f"{prefix} {node.name}({ast.unparse(node.args)})"
            if node.returns is not None:
                sig += f" -> {ast.unparse(node.returns)}"
            return sig
    return None


def callee_signatures(functions: list[FunctionInfo]) -> dict[str, list[str]]:
    """target -> signatures of the project functions it calls (sorted, deterministic)."""
    by_name: dict[str, list[tuple[str, str]]] = {}
    for fn in functions:
        sig = signature_of(fn.source)
        if sig is None:
            continue
        short = fn.target.split("::")[-1].split(".")[-1]
        by_name.setdefault(short, []).append((fn.target, sig))

    result: dict[str, list[str]] = {}
    for fn in functions:
        found: list[str] = []
        for name in sorted(called_names(fn.source)):
            matches = [m for m in by_name.get(name, []) if m[0] != fn.target]   # ignore self-calls
            if not matches or len(matches) > MAX_AMBIGUOUS:
                continue
            found.extend(f"{sig}  # {target}" for target, sig in matches)
        result[fn.target] = found[:MAX_PER_FUNCTION]
    return result
