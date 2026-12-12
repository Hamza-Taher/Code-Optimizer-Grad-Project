"""O3 Performance Critic orchestrator (O3-A stubs + O3-B benchmarks)."""

from __future__ import annotations

from typing import Callable

from optimization.critic_benchmarks import (
    baseline_medians_from_report,
    benchmark_iteration_stats,
    gate3_check,
)
from optimization.critic_verdict import finalize_verdict
from optimization.models import (
    BaselineReport,
    CandidateBatch,
    CriticVerdict,
    HotspotPlanItem,
    RejectReason,
)
from optimization.stage_config import OptimizationStageConfig

CorrectnessChecker = Callable[[HotspotPlanItem, CandidateBatch], dict[str, tuple[bool, bool]]]
BenchmarkRunner = Callable[
    [HotspotPlanItem, CandidateBatch, BaselineReport, OptimizationStageConfig],
    dict[str, dict[str, list[float]]],
]


def default_correctness_stub(
    _item: HotspotPlanItem,
    batch: CandidateBatch,
) -> dict[str, tuple[bool, bool]]:
    """O3-A stub: mark all candidates passing unless explicitly set on model."""
    out: dict[str, tuple[bool, bool]] = {}
    for cand in batch.candidates:
        tests_ok = cand.tests_passed if cand.tests_passed is not None else True
        equiv_ok = cand.equivalence_ok if cand.equivalence_ok is not None else True
        out[cand.id] = (tests_ok, equiv_ok)
    return out


def default_benchmark_runner_stub(
    item: HotspotPlanItem,
    batch: CandidateBatch,
    baseline: BaselineReport,
    config: OptimizationStageConfig,
) -> dict[str, dict[str, list[float]]]:
    """O3-B default: derive candidate timings as scaled baseline medians."""
    baseline_map = baseline_medians_from_report(baseline, iterations=config.benchmark_iterations)
    primary = item.validation_benchmarks[0].key if item.validation_benchmarks else (
        baseline.timings[0].key if baseline.timings else "bench"
    )
    results: dict[str, dict[str, list[float]]] = {}
    for cand in batch.candidates:
        factor = 0.85 if "fast" in cand.id else 1.0
        candidate_map: dict[str, list[float]] = {}
        for key, samples in baseline_map.items():
            candidate_map[key] = [s * factor for s in samples]
        results[cand.id] = candidate_map
    _ = primary
    return results


def run_performance_critic(
    item: HotspotPlanItem,
    batch: CandidateBatch,
    baseline: BaselineReport,
    config: OptimizationStageConfig | None = None,
    *,
    correctness_checker: CorrectnessChecker | None = None,
    benchmark_runner: BenchmarkRunner | None = None,
) -> CriticVerdict:
    if not batch.candidates:
        return CriticVerdict(
            hotspot_id=item.id,
            gate3_passed=False,
            reject_reasons=[
                RejectReason(code="empty_batch", message=batch.empty_batch_reason or "no candidates")
            ],
        )

    config = config or OptimizationStageConfig()
    correctness_checker = correctness_checker or default_correctness_stub
    benchmark_runner = benchmark_runner or default_benchmark_runner_stub

    correctness = correctness_checker(item, batch)
    timing_maps = benchmark_runner(item, batch, baseline, config)
    baseline_map = baseline_medians_from_report(baseline, iterations=config.benchmark_iterations)

    primary_key = item.validation_benchmarks[0].key if item.validation_benchmarks else (
        baseline.timings[0].key if baseline.timings else "bench"
    )

    gate3_by_candidate: dict[str, object] = {}
    benchmark_stats: dict[str, list] = {}

    for cand in batch.candidates:
        cand_timings = timing_maps.get(cand.id, baseline_map)
        gate = gate3_check(
            primary_key=primary_key,
            baseline_timings=baseline_map,
            candidate_timings=cand_timings,
            config=config,
        )
        gate3_by_candidate[cand.id] = gate
        benchmark_stats[cand.id] = [
            benchmark_iteration_stats(
                benchmark_key=primary_key,
                baseline_samples=baseline_map.get(primary_key, []),
                candidate_samples=cand_timings.get(primary_key, []),
                config=config,
            )
        ]

    return finalize_verdict(
        hotspot_item=item,
        batch=batch,
        correctness=correctness,
        gate3_by_candidate=gate3_by_candidate,
        benchmark_stats=benchmark_stats,
    )