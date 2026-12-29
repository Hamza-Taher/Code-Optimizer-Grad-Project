"""Build diffs and check which files a patch may touch."""

from __future__ import annotations

import difflib
import hashlib
import re
from pathlib import Path

FORBIDDEN_PATH_RE = re.compile(
    r"(^|/)(tests?|benchmarks?|specs?|__tests__|__mocks__|__snapshots__|node_modules|\.git|[^/]*\.(Unit|Integration)?Tests?)(/|$)",
    re.I,
)
TEST_FILE_RE = re.compile(
    r"(^|/)(test_[^/]*|[^/]*_tests?|tests?|conftest)\.py$|\.(test|spec|bench)\.[cm]?[jt]sx?$|(^|/)test\.[cm]?[jt]sx?$"
    r"|(?-i:Tests?\.(java|cs)$)", re.I)
MAX_FILES_TOUCHED = 5


def is_protected_path(rel: str) -> bool:
    """Tests and benchmarks judge the optimizer, so it may never edit them."""
    rel = rel.replace("\\", "/")
    return bool(FORBIDDEN_PATH_RE.search(rel) or TEST_FILE_RE.search(rel))


def make_diff(rel: str, old: str, new: str) -> str:
    """Unified diff that `git apply` accepts, whatever the line endings."""
    def lines(text: str) -> list[str]:
        return re.findall(r"[^\n]*\n|[^\n]+", text)

    out: list[str] = []
    for line in difflib.unified_diff(lines(old), lines(new), fromfile=f"a/{rel}", tofile=f"b/{rel}"):
        out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(out)


def parse_touched_files(diff: str) -> list[str]:
    files: list[str] = []
    for line in diff.splitlines():
        if line.startswith("+++ ") and not line.startswith("+++ /dev/null"):
            path = line[4:].strip()
            if path.startswith("b/"):
                path = path[2:]
            files.append(path)
    return files


def static_patch_gates(
    diff: str,
    *,
    allow_test_edits: bool = False,
    max_files: int = MAX_FILES_TOUCHED,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if not diff.strip():
        reasons.append("empty diff")
        return False, reasons
    touched = parse_touched_files(diff)
    if not touched:
        reasons.append("no files in diff")
        return False, reasons
    if len(touched) > max_files:
        reasons.append(f"too many files touched: {len(touched)} > {max_files}")
    for f in touched:
        if not allow_test_edits and is_protected_path(f):
            reasons.append(f"forbidden path: {f}")
    return not reasons, reasons


def diff_hash(diff: str) -> str:
    normalized = re.sub(r"\s+", "", diff.strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def apply_file_content(repo_root: Path, rel_path: str, content: str) -> tuple[bool, str]:
    if is_protected_path(rel_path):
        return False, "forbidden path"
    target = repo_root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return True, "written"