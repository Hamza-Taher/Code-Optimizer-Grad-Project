"""Test Writer Phase 5: select verified tests, stage files, and report metrics.

Never executes generated code and never writes inside the target repository.
Only Phase 3/4 results marked 'passed' that match their candidate are staged.

    python -m test_writer.phase5 --candidates results/boltons/repaired_candidates.json \
        --runs results/boltons/repaired_runs.json --out-dir results/boltons/final_tests
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from .models import CandidateFile, CandidateTest, RunResult
from .phase3 import freeze


def _safe_filename(target: str, kind: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_]+", "_", target.split("::")[-1]).strip("_")[:55] or "target"
    digest = hashlib.sha256(f"{target}:{kind}".encode()).hexdigest()[:10]
    return f"test_generated_{base}_{digest}.py"


def _verify(candidate: CandidateTest, run: RunResult) -> str:
    """Return why a passed record cannot be trusted, or '' if it can."""
    if run.gate_violations or run.lint_issues:
        return "unresolved gate or lint violations"
    if not run.frozen_test_code.strip():
        return "empty frozen test code"
    try:
        tree = ast.parse(run.frozen_test_code)
        values = {r.name: r.value_repr for r in run.recorded_values
                  if r.value_repr and not r.suspicious and not r.raised}
        if any(r.name not in values for r in candidate.needs_recording):
            return "unresolved or suspicious recording"
        expected = "\n".join(candidate.imports) + "\n\n\n" + freeze(candidate.test_code, values)
    except SyntaxError as exc:
        return f"invalid Python: {exc.msg}"
    if not any(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in tree.body):
        return "no top-level test function"
    if run.frozen_test_code.rstrip() != expected.rstrip():
        return "frozen code does not match the candidate (stale or edited run file?)"
    return ""


def select_final(candidates: CandidateFile, runs: list[RunResult]):
    """Highest verified passing attempt per (target, kind)."""
    indexed = {(c.target, c.kind, c.attempt): c for c in candidates.candidates}
    chosen: dict[tuple[str, str], RunResult] = {}
    rejected: list[dict] = []
    for r in runs:
        if r.outcome != "passed":
            continue
        candidate = indexed.get((r.target, r.kind, r.attempt))
        reason = "missing candidate" if candidate is None else _verify(candidate, r)
        if reason:
            rejected.append({"target": r.target, "kind": r.kind, "attempt": r.attempt, "reason": reason})
            continue
        pair = (r.target, r.kind)
        if pair not in chosen or r.attempt > chosen[pair].attempt:
            chosen[pair] = r
    return chosen, rejected


def possible_bugs(runs: list[RunResult]) -> list[dict]:
    """Behaviour Phase 3 found suspicious, once each, for a human to read."""
    unique = {(b.target, b.call, b.problem): b.model_dump() for r in runs for b in r.possible_bugs}
    return [unique[k] for k in sorted(unique)]


def build_report(candidates: CandidateFile, runs: list[RunResult], chosen: dict, rejected: list) -> dict:
    jobs = ({(c.target, c.kind) for c in candidates.candidates}
            | {(f.target, f.kind) for f in candidates.failures})
    latest: dict[tuple[str, str], RunResult] = {}
    for r in runs:
        pair = (r.target, r.kind)
        if pair not in latest or r.attempt >= latest[pair].attempt:
            latest[pair] = r
    measured = [r for r in chosen.values() if r.uncovered_after is not None]
    return {
        "schema_version": "1.1",
        "status": "verified_tests_staged" if chosen else "no_verified_tests",
        "job_count": len(jobs),                       # (target, kind) pairs, including failed generations
        "target_count": len({target for target, _ in jobs}),
        "candidate_count": len(candidates.candidates),
        "run_count": len(runs),
        "run_outcomes": dict(sorted(Counter(r.outcome for r in runs).items())),
        "latest_outcomes": dict(sorted(Counter(r.outcome for r in latest.values()).items())),
        "selected_test_files": len(chosen),
        "selected_targets": len({target for target, _ in chosen}),
        "success_rate": round(len(chosen) / len(jobs), 3) if jobs else 0.0,
        "passed_first_attempt": sum(r.attempt == 1 for r in chosen.values()),
        "passed_after_repair": sum(r.attempt > 1 for r in chosen.values()),
        "coverage_measured_for": len(measured),
        "coverage_improved_for": sum(r.coverage_improved for r in measured),
        "previously_missing_branches_hit": sum(r.branches_hit for r in chosen.values()),
        "total_llm_calls_reported": sum(x.llm_calls for x in [*candidates.candidates, *candidates.failures]),
        "total_input_tokens_reported": sum(c.tokens_in for c in candidates.candidates),
        "total_output_tokens_reported": sum(c.tokens_out for c in candidates.candidates),
        "possible_bug_count": len(possible_bugs(runs)),
        "note": "Token totals exclude failed generations. Each test passed alone, not as one suite.",
        "rejected_pass_records": rejected,
    }


def publish(candidates: CandidateFile, runs: list[RunResult], out_dir: Path) -> dict:
    out_dir = Path(out_dir).resolve()
    repo = Path(candidates.root).resolve()
    if out_dir == repo or repo in out_dir.parents:
        raise ValueError(f"Output directory must be outside the target repository: {repo}")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {out_dir}")

    chosen, rejected = select_final(candidates, runs)
    flagged = {(c.target, c.kind, c.attempt): c.flagged for c in candidates.candidates}
    report = build_report(candidates, runs, chosen, rejected)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    # build in a temporary folder so a crash never leaves a half-filled output directory
    staging = Path(tempfile.mkdtemp(prefix=".staging_", dir=out_dir.parent))
    try:
        manifest = []
        for (target, kind), r in sorted(chosen.items()):
            name = _safe_filename(target, kind)
            data = (r.frozen_test_code.rstrip() + "\n").encode("utf-8")
            (staging / name).write_bytes(data)        # bytes: the hash also matches on Windows
            manifest.append({"target": target, "kind": kind, "attempt": r.attempt, "file": name,
                             "sha256": hashlib.sha256(data).hexdigest(),
                             "flagged": flagged[(target, kind, r.attempt)],
                             "uncovered_before": r.uncovered_before,
                             "uncovered_after": r.uncovered_after,
                             "branches_hit": r.branches_hit})
        for name, content in (("manifest.json", manifest), ("metrics.json", report),
                              ("possible_bugs.json", possible_bugs(runs))):
            (staging / name).write_text(json.dumps(content, indent=2), encoding="utf-8")
        if out_dir.exists():
            out_dir.rmdir()                           # checked above: it is empty
        staging.rename(out_dir)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--runs", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    candidates = CandidateFile.model_validate_json(Path(a.candidates).read_text(encoding="utf-8"))
    raw = json.loads(Path(a.runs).read_text(encoding="utf-8"))
    runs = [RunResult.model_validate(r) for r in raw]
    try:
        report = publish(candidates, runs, Path(a.out_dir))
    except (ValueError, FileExistsError) as exc:
        ap.error(str(exc))
    print(f"{report['selected_test_files']} verified tests staged; status={report['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
