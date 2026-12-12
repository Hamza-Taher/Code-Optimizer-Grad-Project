"""Rule-based Python source transforms for O2 (no LLM)."""

from __future__ import annotations

import ast
import difflib
import re
from pathlib import Path

from optimization.models import ApproachTag, CodeMapGraph


def _parse_symbol(symbol_id: str) -> tuple[str, str] | None:
    if not symbol_id.startswith("sym_") or ":" not in symbol_id:
        return None
    rest = symbol_id[4:]
    file_part, _, name = rest.partition(":")
    return file_part, name


def _resolve_rel_path(graph: CodeMapGraph, file_name: str) -> str | None:
    for _fid, rel in graph.files.items():
        if Path(rel).name == file_name:
            return rel
    return None


def _replace_range_len_with_enumerate(source: str, func_name: str) -> str | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    changed = False
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name != func_name:
            continue
        new_body: list[ast.stmt] = []
        for stmt in node.body:
            if isinstance(stmt, ast.For) and isinstance(stmt.iter, ast.Call):
                call = stmt.iter
                if (
                    isinstance(call.func, ast.Name)
                    and call.func.id == "range"
                    and len(call.args) == 1
                    and isinstance(call.args[0], ast.Call)
                    and isinstance(call.args[0].func, ast.Name)
                    and call.args[0].func.id == "len"
                ):
                    seq = call.args[0].args[0]
                    idx = stmt.target.id if isinstance(stmt.target, ast.Name) else "i"
                    item_var = "_opt_item"
                    new_body.append(
                        ast.For(
                            target=ast.Tuple(
                                elts=[
                                    ast.Name(id=idx, ctx=ast.Store()),
                                    ast.Name(id=item_var, ctx=ast.Store()),
                                ],
                                ctx=ast.Store(),
                            ),
                            iter=ast.Call(
                                func=ast.Name(id="enumerate", ctx=ast.Load()),
                                args=[seq],
                                keywords=[],
                            ),
                            body=stmt.body,
                            orelse=stmt.orelse,
                        )
                    )
                    changed = True
                    continue
            new_body.append(stmt)
        node.body = new_body
    if not changed:
        return None
    ast.fix_missing_locations(tree)
    return ast.unparse(tree) + "\n"


def _inject_optimization_marker(source: str, func_name: str, strategy: ApproachTag) -> str | None:
    lines = source.splitlines()
    marker = f"    # opt:{strategy}"
    for i, line in enumerate(lines):
        if re.match(rf"def\s+{re.escape(func_name)}\s*\(", line):
            if i + 1 < len(lines) and lines[i + 1].strip().startswith("# opt:"):
                return None
            lines.insert(i + 1, marker)
            return "\n".join(lines) + ("\n" if source.endswith("\n") else "")
    return None


def transform_python_source(
    source: str,
    func_name: str,
    strategy: ApproachTag,
) -> str | None:
    if strategy == "algo_replace":
        return _replace_range_len_with_enumerate(source, func_name)
    return _inject_optimization_marker(source, func_name, strategy)


def generate_python_diff(
    repo_path: Path,
    graph: CodeMapGraph,
    symbol_id: str,
    strategy: ApproachTag,
) -> tuple[str, str] | None:
    parsed = _parse_symbol(symbol_id)
    if parsed is None:
        return None
    file_name, func_name = parsed
    rel = _resolve_rel_path(graph, file_name)
    if rel is None:
        return None
    path = repo_path / rel
    if not path.is_file():
        return None
    original = path.read_text(encoding="utf-8")
    updated = transform_python_source(original, func_name, strategy)
    if updated is None or updated == original:
        return None
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=rel,
            tofile=rel,
        )
    )
    return rel, diff