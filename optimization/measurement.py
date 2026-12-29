"""Measure the project: baseline tests, profiles, per-function timings, recorded behavior."""

from __future__ import annotations

import os
import statistics
from collections import Counter
from dataclasses import dataclass, field

from optimization.code_intelligence import split_symbol_id
from optimization.models import (
    BaselineReport,
    BaselineTiming,
    CodeMapGraph,
    ProfilerBundle,
    ProfilerSymbolRow,
)
from optimization.foreign_project import ForeignProject
from optimization.python_project import PythonProject
from optimization.stage_config import OptimizationStageConfig
from optimization.workspace import ProbeResult, ProjectError, Workspace


@dataclass
class Baseline:
    """How the original project behaves."""

    passed: set[str]  # tests that passed every time
    not_passed: dict[str, str]
    durations: dict[str, float]
    suite_seconds: float
    collect_errors: list[list[str]]
    bundles: list[ProfilerBundle] = field(default_factory=list)
    # symbol id -> {test: seconds spent in that function}
    tests_by_symbol: dict[str, dict[str, float]] = field(default_factory=dict)
    # the same without the project functions it calls, where that is known
    own_by_symbol: dict[str, dict[str, float]] = field(default_factory=dict)
    profiled_durations: dict[str, float] = field(default_factory=dict)
    usage: dict[str, dict[str, float]] = field(default_factory=dict)  # symbol id -> calls, cum, own
    report: BaselineReport = field(default_factory=BaselineReport)
    profiled_seconds: float = 0.0
    whole_suite: bool = False  # which test uses which function is unknown, so always run them all

    @property
    def timeout(self) -> float:
        """Limit for a run of the changed code: generous, but it stops endless loops."""
        if self.whole_suite:  # includes building
            return max(300.0, self.suite_seconds * 5)
        return max(60.0, self.suite_seconds * 3 + 30)


def _first_run(project: Workspace, config: OptimizationStageConfig) -> ProbeResult:
    """Run the suite once. Tests that take too long are left out from here on."""
    if not isinstance(project, PythonProject):
        return project.probe("run")
    project.test_limit = min(config.test_limit_s, project.timeout / 2)
    grace = project.test_limit * 2 + 60  # for the test that is running when the time is over
    slow: list[str] = []
    for _ in range(4):
        run = project.probe("run", stop_after=project.timeout, timeout=project.timeout + grace)
        slow += run.too_slow
        project.skip.update(run.too_slow)
        if not run.stuck:
            break
    if slow:
        project.warnings.append(
            f"{len(slow)} test(s) took longer than {project.test_limit:.0f} s and are ignored, e.g. {slow[0]}")
    if run.not_run:
        project.skip.update(run.not_run)
        project.warnings.append(
            f"only {len(run.outcomes)} of {len(run.outcomes) + len(run.not_run)} tests fit into the time limit of "
            f"{project.timeout} s; the others were not used. Raise --timeout to use them")
    if run.completed and run.seconds > config.slow_suite_s:
        project.workers = max(1, min(config.max_workers, (os.cpu_count() or 2) - 1))
        for test, seconds in run.durations.items():
            name = test.split("::")[0]
            project.file_seconds[name] = project.file_seconds.get(name, 0.0) + seconds
    return run


def measure_baseline(project: Workspace, config: OptimizationStageConfig | None = None) -> Baseline:
    """Run the suite twice and keep the tests that pass both times."""
    config = config or OptimizationStageConfig()
    runs: list[ProbeResult] = []
    for _ in range(2):
        if runs:  # leave room for a first run that only just fitted into the limit
            limit = max(project.timeout, runs[0].seconds * 2 + 60)
            run = project.run_suite("run", expected=runs[0].passed, timeout=limit)
        else:
            run = _first_run(project, config)
        if run.timed_out:
            raise ProjectError(
                f"the tests did not finish within {project.timeout} s; raise --timeout, or pick fewer tests "
                f"with --test-args. Last output:\n{run.output[-800:]}"
            )
        if not run.completed:
            raise ProjectError(f"the tests could not be run:\n{run.output[-2000:]}")
        runs.append(run)
        if not run.passed:
            break
    if not runs[0].passed or not runs[-1].passed:
        errors = "\n".join(e[1] for e in runs[0].collect_errors[:2])
        raise ProjectError(
            "no passing tests were found. Without them an optimization cannot be checked.\n"
            + (errors or runs[0].output[-1500:])
        )
    first, second = runs
    passed = first.passed & second.passed
    return Baseline(
        passed=passed,
        not_passed={t: o for t, o in {**first.outcomes, **second.outcomes}.items() if t not in passed},
        durations={t: min(first.durations.get(t, 0.0), second.durations.get(t, 0.0)) for t in passed},
        suite_seconds=first.seconds if second.parallel else max(first.seconds, second.seconds),
        collect_errors=first.collect_errors,
        whole_suite=isinstance(project, ForeignProject),
    )


def profile_project(
    project: Workspace,
    baseline: Baseline,
    graph: CodeMapGraph,
    lines: dict[tuple[str, int, str], str],
    config: OptimizationStageConfig,
) -> None:
    """Profile the test bodies and fill in the baseline's bundles, timings and test map."""
    wall: dict[str, list[float]] = {}
    for i in range(config.min_profiler_runs):
        run = project.run_suite("profile", expected=baseline.passed, timeout=max(project.timeout, baseline.timeout * 4))
        if not run.completed:
            raise ProjectError(f"the profiling run did not finish:\n{run.output[-1500:]}")
        total = run.total or sum(run.durations.values()) or 1.0
        if i == 0:
            baseline.profiled_seconds = total
            baseline.profiled_durations = run.durations
        rows = []
        for key, row in run.functions.items():
            rel, line, name = key.rsplit(":", 2)
            sid = lines.get((rel, int(line), name))
            if sid is None:
                continue
            rows.append(ProfilerSymbolRow(
                symbol_id=sid,
                file_id=graph.symbols[sid].file_id,
                inclusive_pct=round(min(100.0 * row["cum"] / total, 100.0), 3),
                sample_count=row["calls"],
            ))
            wall.setdefault(sid, []).append(row["cum"])
            if i == 0:
                baseline.tests_by_symbol[sid] = {t: s for t, s in row["tests"].items() if t in baseline.passed}
                baseline.own_by_symbol[sid] = row.get("own_tests", {})
                baseline.usage[sid] = {"calls": row["calls"], "cum": row["cum"], "own": row.get("own", row["cum"])}
        rows.sort(key=lambda r: r.inclusive_pct, reverse=True)
        baseline.bundles.append(ProfilerBundle(run_id=f"profile_run_{i + 1}", symbols=rows))
    share = {r.symbol_id: r.inclusive_pct / 100 for r in baseline.bundles[0].symbols}
    baseline.report = BaselineReport(timings=[
        BaselineTiming(key=sid, median_wall_s=statistics.median(times), share=share.get(sid, 0.0))
        for sid, times in wall.items()
    ])


def tests_for(baseline: Baseline, sid: str, config: OptimizationStageConfig) -> list[str]:
    """The passing tests that show a change to a function best.

    They spend much time in it, and little elsewhere: in a large project the longest tests do
    so many other things that no change to one function could be seen in them.
    """
    if baseline.whole_suite:
        return sorted(baseline.passed)
    tests = baseline.tests_by_symbol.get(sid, {})
    return sorted(tests, key=lambda t: tests[t] * _share(baseline, t, tests[t]), reverse=True)[: config.tests_per_hotspot]


def _share(baseline: Baseline, test: str, seconds: float) -> float:
    return min(seconds / max(baseline.profiled_durations.get(test, 0.0), seconds, 1e-9), 1.0)


def best_share(baseline: Baseline, sid: str, *, with_callees: bool) -> float:
    """The largest part of any test that a change to this function could save."""
    if baseline.whole_suite:
        return 1.0
    tests = (baseline.tests_by_symbol if with_callees else baseline.own_by_symbol).get(sid, {})
    return max((_share(baseline, t, s) for t, s in tests.items() if t in baseline.passed), default=0.0)


def benchmark_pair(
    project: Workspace,
    sid: str,
    old: str,
    new: str,
    tests: list[str],
    baseline: Baseline,
    config: OptimizationStageConfig,
    pairs: int,
    samples: tuple[dict[str, list[float]], dict[str, list[float]]] | None = None,
) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    """Time both versions in alternating processes, so slow drift affects them equally.

    Returns {key: samples} for each version. "tests" is the total over all tests; every test
    that is long enough also gets its own key. The file is left as `new`.
    """
    rel, qualname = split_symbol_id(sid)
    if isinstance(project, ForeignProject):
        return project.benchmark(rel, qualname, old, new, pairs, samples, set(tests), baseline.timeout)
    result = samples or ({}, {})
    durations = {t: baseline.durations[t] for t in tests}
    guarded = [t for t in tests if durations[t] >= config.min_secondary_test_s] if len(tests) > 1 else []
    try:
        for i in range(pairs):
            for side in ((0, 1) if i % 2 == 0 else (1, 0)):
                project.write(rel, new if side else old)
                run = project.probe(
                    "bench", tests=tests, durations=durations, timeout=baseline.timeout,
                    seconds=config.benchmark_seconds, max_repeats=config.max_repeats,
                )
                if any(not run.samples.get(t) for t in tests):
                    raise ProjectError("a test failed while being timed")
                best = {t: min(run.samples[t]) for t in tests}
                result[side].setdefault("tests", []).append(sum(best.values()))
                for t in guarded:
                    result[side].setdefault(t, []).append(best[t])
    finally:
        project.write(rel, new)
    return result


def record_behavior(project: Workspace, sid: str, tests: list[str], baseline: Baseline) -> ProbeResult:
    """Run the tests while noting what the function returned for each set of arguments."""
    rel, qualname = split_symbol_id(sid)
    return project.probe(
        "record", tests=tests, timeout=baseline.timeout * 4,
        file=rel, qualname=qualname, function=qualname.rpartition(".")[2],
    )


def compare_behavior(before: list[ProbeResult], after: ProbeResult) -> tuple[int, int]:
    """(matching, different) inputs. Inputs whose results varied between runs are ignored."""
    same = different = 0
    votes: Counter[str] = Counter()
    for run in before:
        votes.update(k for k, v in run.records.items() if len(v) == 1 and v == before[0].records.get(k))
    for key, count in votes.items():
        if count == len(before) and (key in after.records or after.all_recorded):
            if after.records.get(key) == before[0].records[key]:
                same += 1
            else:
                different += 1
    return same, different


def check_tests(run: ProbeResult, expected: set[str]) -> str:
    """Empty when every expected test passed, otherwise what went wrong."""
    if run.timed_out or expected & set(run.too_slow):
        return "the tests ran far longer than before"
    if not run.completed:
        return f"the tests stopped early: {run.output[-300:]}"
    broken = sorted(t for t in expected if run.outcomes.get(t) != "passed")
    return f"{len(broken)} test(s) no longer pass, e.g. {broken[0]}" if broken else ""
