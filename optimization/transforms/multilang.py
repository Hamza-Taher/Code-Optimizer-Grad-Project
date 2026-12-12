"""Non-Python transform hooks (markers / future LLM)."""

from __future__ import annotations

import difflib
from pathlib import Path

from optimization.models import ApproachTag, CodeMapGraph


def generate_marker_diff(
    repo_path: Path,
    graph: CodeMapGraph,
    symbol_id: str,
    strategy: ApproachTag,
) -> tuple[str, str] | None:
    """Insert a comment marker for JS/Java/C# sources (safe no-op perf, pipeline smoke)."""
    sym = graph.symbols.get(symbol_id)
    if sym is None:
        return None
    rel = graph.files.get(sym.file_id)
    if rel is None:
        return None
    path = repo_path / rel
    if not path.is_file():
        return None
    original = path.read_text(encoding="utf-8", errors="replace")
    marker = f"// opt:{strategy}\n"
    if rel.endswith(".py"):
        marker = f"# opt:{strategy}\n"
    if marker.strip() in original:
        return None
    updated = marker + original
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=rel,
            tofile=rel,
        )
    )
    return rel, diff