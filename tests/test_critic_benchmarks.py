import random

from optimization.critic_benchmarks import bootstrap_speedup_ci, discard_warmup, gate3_check
from optimization.stage_config import OptimizationStageConfig


def test_discard_warmup_removes_prefix():
    assert discard_warmup([1, 2, 3, 4, 5], 2) == [3, 4, 5]


def test_gate3_passes_for_clear_speedup():
    config = OptimizationStageConfig(noise_floor=0.02, benchmark_warmup=0)
    baseline = {"bench": [1.0] * 12}
    candidate = {"bench": [0.5] * 12}
    result = gate3_check(
        primary_key="bench",
        baseline_timings=baseline,
        candidate_timings=candidate,
        config=config,
    )
    assert result.passed
    assert result.ci_low > 1.02
    assert result.speedup_median > 1.5


def test_gate3_fails_regression_on_secondary_key():
    config = OptimizationStageConfig(noise_floor=0.02, benchmark_warmup=0, regression_tolerance=0.03)
    baseline = {"primary": [1.0] * 12, "secondary": [1.0] * 12}
    candidate = {"primary": [0.5] * 12, "secondary": [1.2] * 12}
    result = gate3_check(
        primary_key="primary",
        baseline_timings=baseline,
        candidate_timings=candidate,
        config=config,
    )
    assert not result.passed
    assert result.regression_violations


def test_bootstrap_ci_is_deterministic_with_seed():
    b = [1.0, 1.1, 0.9, 1.0, 1.05]
    c = [0.8, 0.85, 0.82, 0.79, 0.81]
    a = bootstrap_speedup_ci(b, c, seed=7)
    random.seed(7)
    b2 = bootstrap_speedup_ci(b, c, seed=7)
    assert a == b2