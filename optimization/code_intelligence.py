"""Build code_map.json from a repository (multi-language symbols + Python import edges)."""

from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path

from optimization.models import CodeMapGraph, CodeMapSymbol

_JS_FN = re.compile(r"function\s+(\w+)\s*\(")
_JS_ARROW = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>")
_JAVA_FN = re.compile(r"(?:public|private|protected|static|\s)+[\w<>\[\]]+\s+(\w+)\s*\([^)]*\)\s*\{")


def profiler_symbol_id(rel_path: str, name: str) -> str:
    """Canonical symbol id shared with Python profiler adapter."""
    return f"sym_{Path(rel_path).name}:{name}"


def _symbol_id(file_id: str, name: str) -> str:
    return f"sym_{hash(file_id + ':' + name) & 0xFFFFFFFF:08x}"


def _file_id(rel: str) -> str:
    return f"f_{uuid.uuid5(uuid.NAMESPACE_URL, rel).hex[:12]}"


def _analyze_python(
    path: Path,
    rel: str,
    symbols: dict[str, CodeMapSymbol],
    edges: list[tuple[str, str]],
    files: dict[str, str],
) -> None:
    fid = _file_id(rel)
    files[fid] = rel
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    except SyntaxError:
        sid = _symbol_id(fid, "<module>")
        symbols[sid] = CodeMapSymbol(
            symbol_id=sid, file_id=fid, syntax_error=True, excluded=True, exclude_reason="syntax_error"
        )
        return

    module_sid = _symbol_id(fid, "<module>")
    symbols[module_sid] = CodeMapSymbol(symbol_id=module_sid, file_id=fid)

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            complexity = 1 + sum(1 for _ in ast.walk(node) if isinstance(_, (ast.If, ast.For, ast.While, ast.Try)))
            sid = profiler_symbol_id(rel, node.name)
            symbols[sid] = CodeMapSymbol(
                symbol_id=sid,
                file_id=fid,
                cyclomatic_complexity=float(complexity),
                io_boundary=any(
                    isinstance(n, ast.Call) and isinstance(getattr(n.func, "id", None), str) and n.func.id in {"open", "print"}
                    for n in ast.walk(node)
                ),
            )
            for imp in ast.walk(node):
                if isinstance(imp, ast.Call) and isinstance(imp.func, ast.Name):
                    pass
        elif isinstance(node, ast.ClassDef):
            sid = _symbol_id(fid, node.name)
            symbols[sid] = CodeMapSymbol(symbol_id=sid, file_id=fid, cyclomatic_complexity=1.0)

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            dst = _symbol_id(_file_id(node.module.replace(".", "/") + ".py"), "<module>")
            if dst in symbols:
                edges.append((module_sid, dst))


def _analyze_regex(
    path: Path,
    rel: str,
    patterns: list[re.Pattern[str]],
    symbols: dict[str, CodeMapSymbol],
    files: dict[str, str],
) -> None:
    fid = _file_id(rel)
    files[fid] = rel
    text = path.read_text(encoding="utf-8", errors="replace")
    names: set[str] = set()
    for pat in patterns:
        names.update(pat.findall(text))
    for name in names:
        sid = _symbol_id(fid, name)
        if sid not in symbols:
            symbols[sid] = CodeMapSymbol(symbol_id=sid, file_id=fid, cyclomatic_complexity=1.0)


def build_code_map(repo_path: Path) -> CodeMapGraph:
    repo = repo_path.resolve()
    symbols: dict[str, CodeMapSymbol] = {}
    files: dict[str, str] = {}
    edges: list[tuple[str, str]] = []
    skip_dirs = {".git", "node_modules", "__pycache__", "venv", ".venv", "build", "dist"}

    for path in repo.rglob("*"):
        if not path.is_file():
            continue
        if any(part in skip_dirs for part in path.parts):
            continue
        rel = str(path.relative_to(repo)).replace("\\", "/")
        if rel.startswith("tests/") or "/tests/" in rel:
            continue

        lower = rel.lower()
        if lower.endswith(".py"):
            _analyze_python(path, rel, symbols, edges, files)
        elif lower.endswith((".js", ".ts", ".jsx", ".tsx")):
            _analyze_regex(path, rel, [_JS_FN, _JS_ARROW], symbols, files)
        elif lower.endswith(".java"):
            _analyze_regex(path, rel, [_JAVA_FN], symbols, files)
        elif lower.endswith(".cs"):
            _analyze_regex(path, rel, [re.compile(r"(?:public|private|protected|internal)\s+\w+\s+(\w+)\s*\(")], symbols, files)

    # fan-in counts
    fan_in: dict[str, int] = {}
    for _a, b in edges:
        fan_in[b] = fan_in.get(b, 0) + 1
    for sid, sym in symbols.items():
        symbols[sid] = sym.model_copy(update={"fan_in": fan_in.get(sid, sym.fan_in)})

    return CodeMapGraph(files=files, symbols=symbols, edges=edges)


def write_code_map(repo_path: Path, out_path: Path) -> CodeMapGraph:
    graph = build_code_map(repo_path)
    out_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return graph