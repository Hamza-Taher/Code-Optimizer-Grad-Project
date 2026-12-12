"""O0 profiler bundle capture via ecosystem adapters."""

from __future__ import annotations

import json
from pathlib import Path

from optimization.models import ProfilerBundle
from optimization.recipes import StageRecipes
from optimization.sandbox.adapters.registry import get_adapter
from optimization.sandbox.runner import StepResult
from optimization.stage_config import OptimizationStageConfig


def capture_profiler_bundles(
    repo_path: Path,
    recipes: StageRecipes,
    config: OptimizationStageConfig,
    *,
    output_dir: Path | None = None,
) -> tuple[list[ProfilerBundle], list[StepResult]]:
    primary = recipes.primary()
    adapter = get_adapter(primary.ecosystem)
    cwd = repo_path / recipes.sub_project_path if recipes.sub_project_path else repo_path
    bundles: list[ProfilerBundle] = []
    steps: list[StepResult] = []

    install = adapter.run_install(primary, cwd)
    steps.append(install)

    for i in range(config.min_profiler_runs):
        run_id = f"profile_run_{i + 1}"
        bundle = adapter.capture_profiler_bundle(primary, cwd, run_id)
        bundles.append(bundle)
        if output_dir is not None:
            out = output_dir / "profiler_bundles"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{run_id}.json").write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
    return bundles, steps


def ensure_profiler_bundles(
    artifacts_dir: Path,
    repo_path: Path | None,
    recipes: StageRecipes,
    config: OptimizationStageConfig,
    *,
    capture_if_missing: bool = True,
) -> list[ProfilerBundle]:
    bundles_dir = artifacts_dir / "profiler_bundles"
    bundles: list[ProfilerBundle] = []
    if bundles_dir.is_dir():
        for path in sorted(bundles_dir.glob("*.json")):
            bundles.append(ProfilerBundle.model_validate(json.loads(path.read_text(encoding="utf-8"))))
    if len(bundles) >= config.min_profiler_runs:
        return bundles
    if capture_if_missing and repo_path is not None:
        captured, _ = capture_profiler_bundles(repo_path, recipes, config, output_dir=artifacts_dir)
        return captured
    return bundles