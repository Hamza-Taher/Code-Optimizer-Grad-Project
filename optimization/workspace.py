"""Temporary workspace for applying patches and running sandbox commands."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from optimization.patch_apply import apply_unified_diff


class OptimizationWorkspace:
    def __init__(self, repo_path: Path):
        self.source = repo_path.resolve()
        self.root = Path(tempfile.mkdtemp(prefix="opt-ws-"))
        shutil.copytree(
            self.source,
            self.root,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules", ".venv", "venv"),
        )

    def cwd(self, sub_path: str = "") -> Path:
        if not sub_path:
            return self.root
        return self.root / sub_path.replace("/", "\\").replace("\\", "/")

    def apply_patch(self, diff: str) -> tuple[bool, str]:
        return apply_unified_diff(self.root, diff)

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def __enter__(self) -> OptimizationWorkspace:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()