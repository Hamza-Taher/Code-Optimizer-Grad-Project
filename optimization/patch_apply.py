"""Apply unified diffs and static patch gates."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

FORBIDDEN_PATH_RE = re.compile(
    r"(^|/)(tests?|benchmark|__snapshots__|node_modules|\.git)(/|$)",
    re.I,
)
MAX_FILES_TOUCHED = 5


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
        if not allow_test_edits and FORBIDDEN_PATH_RE.search(f.replace("\\", "/")):
            reasons.append(f"forbidden path: {f}")
    return not reasons, reasons


def diff_hash(diff: str) -> str:
    normalized = re.sub(r"\s+", "", diff.strip())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _apply_hunks(lines: list[str], hunks: list[list[str]]) -> list[str] | None:
    result: list[str] = []
    line_no = 0
    for hunk in hunks:
        if not hunk or not hunk[0].startswith("@@"):
            continue
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", hunk[0])
        if not m:
            return None
        start_old = int(m.group(1)) - 1
        while line_no < start_old and line_no < len(lines):
            result.append(lines[line_no])
            line_no += 1
        for hl in hunk[1:]:
            if hl.startswith(" "):
                if line_no >= len(lines):
                    return None
                result.append(lines[line_no])
                line_no += 1
            elif hl.startswith("-"):
                line_no += 1
            elif hl.startswith("+"):
                result.append(hl[1:] + "\n")
        while line_no < len(lines):
            result.append(lines[line_no])
            line_no += 1
        lines = result
        result = []
        line_no = 0
    if not hunks:
        return lines
    return lines


def _git_apply(repo_root: Path, diff: str) -> tuple[bool, str]:
    import shutil
    import subprocess

    if not shutil.which("git"):
        return False, "git not available"
    try:
        proc = subprocess.run(
            ["git", "apply", "--unsafe-paths", "-"],
            input=diff,
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proc.returncode == 0:
            return True, "git apply"
        return False, proc.stderr or proc.stdout or "git apply failed"
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)


def apply_unified_diff(repo_root: Path, diff: str) -> tuple[bool, str]:
    ok, reasons = static_patch_gates(diff, allow_test_edits=False)
    if not ok:
        return False, "; ".join(reasons)

    git_ok, git_msg = _git_apply(repo_root, diff)
    if git_ok:
        return True, git_msg

    sections = re.split(r"(?=^--- )", diff, flags=re.MULTILINE)
    for section in sections:
        if not section.strip():
            continue
        lines = section.splitlines()
        rel = None
        hunks: list[list[str]] = []
        current: list[str] = []
        for line in lines:
            if line.startswith("--- ") and not line.startswith("--- /dev/null"):
                rel = line[4:].strip()
                if rel.startswith("a/"):
                    rel = rel[2:]
            elif line.startswith("@@"):
                if current:
                    hunks.append(current)
                current = [line]
            elif current is not None and (line.startswith((" ", "+", "-")) or line == r"\ No newline at end of file"):
                if line.startswith((" ", "+", "-")):
                    current.append(line)
        if current:
            hunks.append(current)
        if not rel:
            continue
        target = repo_root / rel
        if not target.is_file():
            return False, f"missing file: {rel}"
        original = target.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        patched = _apply_hunks(original, hunks)
        if patched is None:
            return False, f"failed to apply hunk in {rel}"
        target.write_text("".join(patched), encoding="utf-8")
    return True, "applied"


def apply_file_content(repo_root: Path, rel_path: str, content: str) -> tuple[bool, str]:
    ok, reasons = static_patch_gates(
        f"--- a/{rel_path}\n+++ b/{rel_path}\n",
        allow_test_edits=False,
    )
    if FORBIDDEN_PATH_RE.search(rel_path.replace("\\", "/")):
        return False, "forbidden path"
    target = repo_root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return True, "written"