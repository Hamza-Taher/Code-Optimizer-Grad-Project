"""extract.py - Phase 1, part 1: list every function in the given Python files."""
from __future__ import annotations

import ast
from pathlib import Path

from .models import FunctionInfo


class _Collector(ast.NodeVisitor):
    def __init__(self, rel_path: str, source: str) -> None:
        self.rel_path = rel_path
        self.source = source
        self.stack: list[str] = []
        self.found: list[FunctionInfo] = []

    def _visit_func(self, node) -> None:
        qualname = ".".join(self.stack + [node.name])
        self.found.append(FunctionInfo(
            target=f"{self.rel_path}::{qualname}",
            file=self.rel_path,
            lineno=node.lineno,
            source=ast.get_source_segment(self.source, node) or "",
        ))
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


def extract_functions(root: Path, rel_paths: list[str]) -> tuple[list[FunctionInfo], list[str]]:
    """Return (functions, warnings) for the given .py files (paths relative to root)."""
    functions: list[FunctionInfo] = []
    warnings: list[str] = []
    for rel in sorted(set(rel_paths)):
        if not rel.endswith(".py"):
            continue
        try:
            source = (Path(root) / rel).read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError) as exc:
            warnings.append(f"Could not parse {rel}: {exc}")
            continue
        collector = _Collector(rel, source)
        collector.visit(tree)
        functions.extend(collector.found)
    return functions, warnings