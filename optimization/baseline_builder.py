"""Build or extend baseline_report.json from live benchmark samples."""

from __future__ import annotations

from pathlib import Path

from optimization.critic_benchmarks import discard_warmup, median_p95
from optimization.models import BaselineReport, BaselineTiming, HotspotPlanItem
from optimization.recipes import StageRecipes
from optimization.sandbox.adapters.registry import get_adapter
from optimization.stage_config import OptimizationStageConfig


def capture_baseline_timings(
    repo_path: Path,
    recipes: StageRecipes,
    plan_items: list[HotspotPlanItem],
    config: OptimizationStageConfig,
) -> BaselineReport:
    primary = recipes.primary()
    adapter = get_adapter(primary.ecosystem)
    cwd = repo_path / recipes.sub_project_path if recipes.sub_project_path else repo_path
    adapter.run_install(primary, cwd)

    keys: list[str] = []
    for item in plan_items:
        for b in item.validation_benchmarks:
            if b.key not in keys:
                keys.append(b.key)
    if not keys:
        keys = ["suite_wall"]

    timings: list[BaselineTiming] = []
    total_share = 0.0
    raw: dict[str, float] = {}
    for key in keys:
        samples = adapter.measure_benchmark_samples(
            primary,
            cwd,
            key,
            iterations=config.benchmark_iterations,
            warmup=config.benchmark_warmup,
        )
        trimmed = discard_warmup(samples, config.benchmark_warmup)
        med, _ = median_p95(trimmed)
        raw[key] = med
        total_share += med

    for key, med in raw.items():
        share = med / total_share if total_share > 0 else 0.0
        timings.append(BaselineTiming(key=key, median_wall_s=med, share=share))

    return BaselineReport(timings=timings)


def merge_baseline(existing: BaselineReport, captured: BaselineReport) -> BaselineReport:
    by_key = {t.key: t for t in existing.timings}
    for t in captured.timings:
        by_key[t.key] = t
    return BaselineReport(timings=list(by_key.values()))