"""step0_coverage.py - Step 0: measure baseline coverage with a config WE control.

Why: a repo's own coverage settings can mislead (itsdangerous measured only its tests).
This writes a temporary rcfile, runs the repo's tests under `coverage --branch`, and
produces coverage.json, which test_strategist reads. The repo is never modified.

    py step0_coverage.py --root path\\to\\repo --out results\\coverage.json
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

RCFILE = """[run]
branch = True
source = .
data_file = {data_file}
omit =
    */tests/*
    */test/*
    */test_*.py
    */*_test.py
    */conftest.py
    */setup.py
    */venv/*
    */.venv/*
    */site-packages/*
"""


class CoverageRun(BaseModel):
    coverage_path: str = ""
    pytest_returncode: int | None = None
    ok: bool = False
    warnings: list[str] = Field(default_factory=list)


def run_baseline_coverage(root: str | Path, out_path: str | Path,
                          pytest_args: list[str] | None = None,
                          timeout: int = 900) -> CoverageRun:
    root = Path(root).resolve()
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = CoverageRun()

    with tempfile.TemporaryDirectory() as tmp:
        rc = Path(tmp) / "coveragerc"
        rc.write_text(RCFILE.format(data_file=(Path(tmp) / ".coverage").as_posix()), encoding="utf-8")
        run_cmd = [sys.executable, "-m", "coverage", "run", f"--rcfile={rc}",
                   "-m", "pytest", "-q", "-p", "no:cacheprovider", *(pytest_args or [])]
        json_cmd = [sys.executable, "-m", "coverage", "json", f"--rcfile={rc}", "-o", str(out_path)]
        try:
            run = subprocess.run(run_cmd, cwd=root, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            result.warnings.append(f"Test run timed out after {timeout}s.")
            return result
        result.pytest_returncode = run.returncode
        if run.returncode not in (0, 1):   # 1 = some tests failed; coverage is still valid
            tail = (run.stdout + run.stderr).strip().splitlines()[-5:]
            result.warnings.append(f"pytest exited with {run.returncode}: " + " | ".join(tail))
        elif run.returncode == 1:
            result.warnings.append("Some baseline tests fail; coverage was still measured.")
        js = subprocess.run(json_cmd, cwd=root, capture_output=True, text=True, timeout=timeout)
        if js.returncode != 0:
            result.warnings.append("coverage json failed: " + (js.stderr or js.stdout).strip()[-200:])
            return result

    result.coverage_path = str(out_path)
    result.ok = out_path.exists()
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="results/coverage.json")
    ap.add_argument("pytest_args", nargs="*", help="extra arguments for pytest")
    a = ap.parse_args()
    r = run_baseline_coverage(a.root, a.out, a.pytest_args)
    print(r.model_dump_json(indent=2))
    sys.exit(0 if r.ok else 1)
