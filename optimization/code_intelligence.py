"""Build the code map of a repository: symbols, sizes, risk hints and Python call edges."""

from __future__ import annotations

import ast
import os
import re
import uuid
from collections import Counter
from pathlib import Path

from optimization.models import CodeMapGraph, CodeMapSymbol
from optimization.patch_apply import is_protected_path
from optimization.transforms.python_transforms import iter_functions

_JS_FN = re.compile(r"function\s+(\w+)\s*\(")
_JS_ARROW = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>")
_JAVA_FN = re.compile(r"(?:public|private|protected|static|\s)+[\w<>\[\]]+\s+(\w+)\s*\([^)]*\)\s*\{")
_CS_FN = re.compile(r"(?:public|private|protected|internal)\s+\w+\s+(\w+)\s*\(")
_REGEX_LANGUAGES = {
    (".js", ".ts", ".jsx", ".tsx"): [_JS_FN, _JS_ARROW],
    (".java",): [_JAVA_FN],
    (".cs",): [_CS_FN],
}
SECURITY_NAME = re.compile(r"auth(?!or)|crypt|passw|secret|signature|csrf", re.I)
_SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", ".tox", ".nox"}


def symbol_id(rel_path: str, qualname: str) -> str:
    """Id shared by the code map, the profiler and the reports."""
    return f"sym_{rel_path}:{qualname}"


def split_symbol_id(sid: str) -> tuple[str, str]:
    """(relative path, qualified name) of a symbol id."""
    rel, _, qualname = sid.removeprefix("sym_").rpartition(":")
    return rel, qualname


def file_id(rel: str) -> str:
    return f"f_{uuid.uuid5(uuid.NAMESPACE_URL, rel).hex[:12]}"


def first_line(func: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """The line number the function's code object reports: its first decorator, if any."""
    return min([func.lineno, *(d.lineno for d in func.decorator_list)])


def _analyze_python(
    path: Path, rel: str, graph: CodeMapGraph, lines: dict[tuple[str, int, str], str], calls: dict[str, set[str]]
) -> None:
    fid = file_id(rel)
    graph.files[fid] = rel
    try:
        tree = ast.parse(path.read_bytes().decode("utf-8"), filename=rel)
    except (SyntaxError, ValueError) as e:
        sid = symbol_id(rel, "<module>")
        graph.symbols[sid] = CodeMapSymbol(
            symbol_id=sid, file_id=fid, syntax_error=True, excluded=True, exclude_reason=type(e).__name__
        )
        return

    functions = list(iter_functions(tree))
    copies = Counter(q for q, _ in functions)
    for qualname, node in functions:
        sid = symbol_id(rel, qualname)
        inner = list(ast.walk(node))
        called = [n.func for n in inner if isinstance(n, ast.Call)]
        names = {f.id if isinstance(f, ast.Name) else f.attr for f in called if isinstance(f, (ast.Name, ast.Attribute))}
        duplicate = copies[qualname] > 1
        graph.symbols[sid] = CodeMapSymbol(
            symbol_id=sid,
            file_id=fid,
            cyclomatic_complexity=1.0 + sum(isinstance(n, (ast.If, ast.For, ast.While, ast.Try)) for n in inner),
            io_boundary=bool(names & {"open", "print"}),
            security_risk=0.8 if SECURITY_NAME.search(f"{rel}:{qualname}") else 0.0,
            excluded=duplicate,
            exclude_reason="defined more than once" if duplicate else "",
        )
        lines[(rel, first_line(node), node.name)] = sid
        calls[sid] = names


def _analyze_regex(path: Path, rel: str, patterns: list[re.Pattern[str]], graph: CodeMapGraph) -> None:
    fid = file_id(rel)
    graph.files[fid] = rel
    text = path.read_text(encoding="utf-8", errors="replace")
    for name in sorted({n for pat in patterns for n in pat.findall(text)}):
        sid = symbol_id(rel, name)
        graph.symbols[sid] = CodeMapSymbol(symbol_id=sid, file_id=fid)


def analyze_repo(repo_path: Path) -> tuple[CodeMapGraph, dict[tuple[str, int, str], str]]:
    """The code map, plus (file, first line, name) -> symbol id for matching profiler rows."""
    repo = repo_path.resolve()
    graph = CodeMapGraph()
    lines: dict[tuple[str, int, str], str] = {}
    calls: dict[str, set[str]] = {}
    for folder, dirs, names in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(names):
            path = Path(folder, name)
            rel = path.relative_to(repo).as_posix()
            if is_protected_path(rel):
                continue
            if name.lower().endswith(".py"):
                _analyze_python(path, rel, graph, lines, calls)
            for suffixes, patterns in _REGEX_LANGUAGES.items():
                if name.lower().endswith(suffixes):
                    _analyze_regex(path, rel, patterns, graph)

    # A call edge is added only when exactly one function has the called name.
    by_name: dict[str, list[str]] = {}
    for sid in calls:
        by_name.setdefault(sid.rpartition(":")[2].rpartition(".")[2], []).append(sid)
    for caller, called in calls.items():
        for name in sorted(called):
            target = by_name.get(name, [])
            if len(target) == 1 and target[0] != caller:
                graph.edges.append((caller, target[0]))
    fan_out, fan_in = Counter(a for a, _ in graph.edges), Counter(b for _, b in graph.edges)
    for sid, sym in graph.symbols.items():
        sym.fan_in, sym.fan_out = fan_in[sid], fan_out[sid]
    return graph, lines


def build_code_map(repo_path: Path) -> CodeMapGraph:
    return analyze_repo(repo_path)[0]
