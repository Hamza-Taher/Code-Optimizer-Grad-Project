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
    default_n_candidates: int = 4
    noise_floor: float = 0.02
    regression_tolerance: float = 0.03
    benchmark_warmup: int = 3
    benchmark_iterations: int = 10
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
