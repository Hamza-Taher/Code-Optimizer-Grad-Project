from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OptimizationStageConfig:
    global_budget: float = 10.0
    top_k: int = 20
    min_profiler_runs: int = 2
    max_profiler_cv: float = 0.35
    min_inclusive_pct: float = 2.0
    min_baseline_timing_share: float = 0.01
    default_n_candidates: int = 6
    noise_floor: float = 0.02
    # Allowed slowdown of any single test that uses the changed function.
    regression_tolerance: float = 0.10
    # Samples below are whole pytest processes that already repeat each test, so none are dropped.
    benchmark_warmup: int = 0
    benchmark_iterations: int = 10
    screening_iterations: int = 3
    obvious_speedup: float = 1.3
    huge_speedup: float = 2.0
    benchmark_seconds: float = 0.6  # time spent repeating the tests inside one process
    max_repeats: int = 200
    tests_per_hotspot: int = 5
    min_secondary_test_s: float = 0.0005  # shorter tests are too noisy to guard regressions
    score_weights: dict[str, float] | None = None

    def weights(self) -> dict[str, float]:
        return self.score_weights or {
            "prof": 0.35,
            "graph": 0.20,
            "cov": 0.15,
            "cpx": 0.10,
            "io": 0.10,
            "risk": 0.05,
            "test": 0.05,
        }
