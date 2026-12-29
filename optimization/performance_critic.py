"""O3 performance critic: accept a candidate only if it is equivalent and really faster."""

from __future__ import annotations

from optimization.code_intelligence import split_symbol_id
from optimization.critic_benchmarks import benchmark_iteration_stats, gate3_check
from optimization.critic_verdict import finalize_verdict
from optimization.foreign_project import ForeignProject
from optimization.measurement import (
    Baseline,
    benchmark_pair,
    check_tests,
    compare_behavior,
    record_behavior,
)
from optimization.models import (
    CandidateBatch,
    CriticVerdict,
    EvidenceItem,
    Gate3CheckResult,
    HotspotPlanItem,
)
from optimization.stage_config import OptimizationStageConfig
from optimization.workspace import ProjectError, Workspace


def run_performance_critic(
    item: HotspotPlanItem,
    batch: CandidateBatch,
    project: Workspace,
    baseline: Baseline,
    tests: list[str],
    config: OptimizationStageConfig,
) -> CriticVerdict:
    """Judge every candidate and leave the winner (or the original code) in the project.

    Cheap checks run first: the function's own tests and recorded results, then a short
    timing, then the full timing. The whole test suite runs only for the fastest passers.
    """
    rel, qualname = split_symbol_id(item.symbol_id)
    old = project.read(rel)
    correctness: dict[str, tuple[bool, bool]] = {}
    gates: dict[str, Gate3CheckResult] = {}
    stats: dict[str, list] = {}
    matches: dict[str, int] = {}
    problems: dict[str, str] = {}

    before = project.recorded.get((rel, qualname)) if isinstance(project, ForeignProject) else None
    before = before or [record_behavior(project, item.symbol_id, tests, baseline) for _ in range(2)]
    try:
        for cand in batch.candidates:
            new = cand.file_patches[rel]
            project.write(rel, new)
            run = record_behavior(project, item.symbol_id, tests, baseline)
            problem = check_tests(run, set(tests))
            same, different = compare_behavior(before, run)
            matches[cand.id] = same
            if not problem and different:
                problem = f"{different} recorded call(s) gave a different result"
            correctness[cand.id] = (not check_tests(run, set(tests)), not different)
            cand.smoke_tests_ok = cand.build_ok = correctness[cand.id][0]
            if problem:
                problems[cand.id] = problem
                continue
            try:
                samples = benchmark_pair(
                    project, item.symbol_id, old, new, tests, baseline, config, config.screening_iterations)
                gate = gate3_check(primary_key="tests", baseline_timings=samples[0],
                                   candidate_timings=samples[1], config=config)
                if gate.passed and gate.ci_low > config.huge_speedup:
                    pass  # no amount of noise explains this
                elif gate.speedup_median > 1 + config.noise_floor:
                    # An obvious win is settled after half the runs; a small one needs them all.
                    half = max(config.benchmark_iterations // 2, config.screening_iterations)
                    for target in (half, config.benchmark_iterations):
                        more = target - len(samples[0]["tests"])
                        samples = benchmark_pair(project, item.symbol_id, old, new, tests, baseline, config, more, samples)
                        gate = gate3_check(primary_key="tests", baseline_timings=samples[0],
                                           candidate_timings=samples[1], config=config)
                        if gate.passed and gate.ci_low > config.obvious_speedup:
                            break
                else:
                    gate.passed = False
            except ProjectError as e:
                correctness[cand.id] = (False, True)
                problems[cand.id] = str(e)
                continue
            gates[cand.id] = gate
            stats[cand.id] = [benchmark_iteration_stats(
                benchmark_key="tests", baseline_samples=samples[0]["tests"],
                candidate_samples=samples[1]["tests"], config=config)]

        passing = [c for c in batch.candidates if c.id in gates and gates[c.id].passed]
        for cand in sorted(passing, key=lambda c: gates[c.id].speedup_median, reverse=True):
            project.write(rel, cand.file_patches[rel])
            # Other languages already ran the whole suite in every step above.
            problem = "" if baseline.whole_suite else check_tests(
                project.run_suite("run", expected=baseline.passed, timeout=baseline.timeout), baseline.passed)
            cand.tests_passed = not problem
            if not problem:
                # The rest are slower; drop them so the verdict cannot pick an untested one.
                for other in passing:
                    if other is not cand and other.tests_passed is None:
                        gates[other.id].passed = False
                break
            correctness[cand.id] = (False, True)
            problems[cand.id] = problem

        verdict = finalize_verdict(
            hotspot_item=item, batch=batch, correctness=correctness,
            gate3_by_candidate=gates, benchmark_stats=stats)
    finally:
        project.write(rel, old)

    for reason in verdict.reject_reasons:
        if reason.message in problems:
            reason.message += f": {problems[reason.message]}"
    winner = next((c for c in batch.candidates if c.id == verdict.winner_candidate_id), None)
    if winner is not None:
        project.write(rel, winner.file_patches[rel])
        winner.equivalence_ok = True
        verdict.evidence += [
            EvidenceItem(kind="test_suite", summary=f"all {len(baseline.passed)} baseline tests still pass"),
            EvidenceItem(kind="equivalence_hash",
                         summary=f"{matches[winner.id]} recorded inputs gave identical results"),
        ]
    return verdict
