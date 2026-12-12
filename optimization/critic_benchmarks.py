"""O3-B benchmark statistics: warmup discard, bootstrap CI, Gate 3 checks."""

from __future__ import annotations

import math
import random
import statistics
from typing import Sequence

from optimization.models import (
    BaselineReport,
    BenchmarkIterationStats,
    Gate3CheckResult,
    RegressionViolation,
)
from optimization.stage_config import OptimizationStageConfig


def discard_warmup(samples: Sequence[float], warmup: int) -> list[float]:
    if warmup <= 0:
        return list(samples)
    if len(samples) <= warmup:
        return []
    return list(samples[warmup:])


def median_p95(samples: Sequence[float]) -> tuple[float, float]:
    if not samples:
        return 0.0, 0.0
    ordered = sorted(samples)
    med = statistics.median(ordered)
    idx = max(int(math.ceil(0.95 * len(ordered))) - 1, 0)
    return med, ordered[idx]


def bootstrap_speedup_ci(
    baseline_samples: Sequence[float],
    candidate_samples: Sequence[float],
    *,
    n_bootstrap: int = 2000,
    confidence: float = 0.95,
    seed: int = 42,
) -> tuple[float, float, float]:
    """Bootstrap 95% CI on speedup ratio (baseline_median / candidate_median)."""
    b = list(baseline_samples)
    c = list(candidate_samples)
    if not b or not c:
        return 1.0, 1.0, 1.0

    rng = random.Random(seed)
    ratios: list[float] = []
    for _ in range(n_bootstrap):
        sb = [b[rng.randrange(0, len(b))] for _ in range(len(b))]
        sc = [c[rng.randrange(0, len(c))] for _ in range(len(c))]
        mb, _ = median_p95(sb)
        mc, _ = median_p95(sc)
        if mc <= 0:
            continue
        ratios.append(mb / mc)
    if not ratios:
        med = statistics.median([statistics.median(b) / statistics.median(c)])
        return med, med, med

    ratios.sort()
    med = statistics.median(ratios)
    alpha = 1.0 - confidence
    lo_idx = int((alpha / 2.0) * (len(ratios) - 1))
    hi_idx = int((1.0 - alpha / 2.0) * (len(ratios) - 1))
    return med, ratios[lo_idx], ratios[hi_idx]


def check_regressions(
    baseline_keys: dict[str, float],
    candidate_keys: dict[str, float],
    *,
    primary_key: str,
    tolerance: float,
) -> list[RegressionViolation]:
    violations: list[RegressionViolation] = []
    for key, base_med in baseline_keys.items():
        if key == primary_key:
            continue
        cand_med = candidate_keys.get(key)
        if cand_med is None or base_med <= 0:
            continue
        slowdown = cand_med / base_med
        if slowdown > 1.0 + tolerance:
            violations.append(
                RegressionViolation(benchmark_key=key, slowdown_ratio=slowdown, tolerance=tolerance)
            )
    return violations


def gate3_check(
    *,
    primary_key: str,
    baseline_timings: dict[str, list[float]],
    candidate_timings: dict[str, list[float]],
    config: OptimizationStageConfig | None = None,
) -> Gate3CheckResult:
    """Accept when bootstrap CI low on speedup exceeds 1 + noise_floor and regressions pass."""
    config = config or OptimizationStageConfig()
    b_raw = baseline_timings.get(primary_key, [])
    c_raw = candidate_timings.get(primary_key, [])
    b = discard_warmup(b_raw, config.benchmark_warmup)
    c = discard_warmup(c_raw, config.benchmark_warmup)
    b_med, _ = median_p95(b)
    c_med, c_p95 = median_p95(c)
    speedup_med, ci_low, ci_high = bootstrap_speedup_ci(b, c, seed=42)

    def med_map(raw_map: dict[str, list[float]]) -> dict[str, float]:
        out: dict[str, float] = {}
        for k, samples in raw_map.items():
            trimmed = discard_warmup(samples, config.benchmark_warmup)
            m, _ = median_p95(trimmed)
            out[k] = m
        return out

    regressions = check_regressions(
        med_map(baseline_timings),
        med_map(candidate_timings),
        primary_key=primary_key,
        tolerance=config.regression_tolerance,
    )
    passed = ci_low > 1.0 + config.noise_floor and not regressions
    return Gate3CheckResult(
        passed=passed,
        speedup_median=speedup_med,
        ci_low=ci_low,
        ci_high=ci_high,
        regression_violations=regressions,
        primary_key=primary_key,
    )


def benchmark_iteration_stats(
    *,
    benchmark_key: str,
    baseline_samples: Sequence[float],
    candidate_samples: Sequence[float],
    config: OptimizationStageConfig | None = None,
) -> BenchmarkIterationStats:
    config = config or OptimizationStageConfig()
    b = discard_warmup(baseline_samples, config.benchmark_warmup)
    c = discard_warmup(candidate_samples, config.benchmark_warmup)
    b_med, _ = median_p95(b)
    c_med, c_p95 = median_p95(c)
    speedup_med, ci_low, ci_high = bootstrap_speedup_ci(b, c, seed=42)
    return BenchmarkIterationStats(
        benchmark_key=benchmark_key,
        baseline_median_s=b_med,
        candidate_median_s=c_med,
        speedup_median=speedup_med,
        p95_s=c_p95,
        ci_low=ci_low,
        ci_high=ci_high,
        warmup_discarded=config.benchmark_warmup,
        measure_iterations=len(c),
    )


def baseline_medians_from_report(
    report: BaselineReport,
    *,
    iterations: int = 10,
) -> dict[str, list[float]]:
    """Synthesize iteration samples from baseline medians (for stub O3 paths)."""
    out: dict[str, list[float]] = {}
    for row in report.timings:
        base = row.median_wall_s
        jitter = max(base * 0.02, 1e-6)
        samples = [base + (i - iterations / 2) * (jitter / iterations) for i in range(iterations + 3)]
        out[row.key] = samples
    return out