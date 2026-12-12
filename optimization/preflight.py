"""O0 preflight: Gate 2 check and artifact validation."""

from __future__ import annotations

import json
from pathlib import Path

from optimization.models import (
    BaselineReport,
    CodeMapGraph,
    OptimizationPreflight,
    ProfilerBundle,
    TestingReport,
    load_json_model,
)
from optimization.stage_config import OptimizationStageConfig

EXIT_NOT_READY = 1

REQUIRED_ARTIFACTS = (
    "testing_report.json",
    "baseline_report.json",
    "code_map.json",
    "profile.json",
)


def _load_optional_profiler_bundles(bundles_dir: Path) -> tuple[list[str], list[ProfilerBundle]]:
    paths: list[str] = []
    bundles: list[ProfilerBundle] = []
    if not bundles_dir.is_dir():
        return paths, bundles
    for path in sorted(bundles_dir.glob("*.json")):
        paths.append(str(path))
        bundles.append(load_json_model(ProfilerBundle, path))  # type: ignore[arg-type]
    return paths, bundles


def run_preflight(
    artifacts_dir: Path,
    *,
    config: OptimizationStageConfig | None = None,
    strict: bool = False,
    profiler_bundles_dir: Path | None = None,
) -> OptimizationPreflight:
    """Validate stage inputs and emit OptimizationPreflight."""
    config = config or OptimizationStageConfig()
    _ = config  # reserved for future profiler capture hooks (M2)
    artifacts_dir = artifacts_dir.resolve()
    blocked: list[str] = []
    checked: dict[str, bool] = {}

    for name in REQUIRED_ARTIFACTS:
        exists = (artifacts_dir / name).is_file()
        checked[name] = exists
        if not exists:
            blocked.append(f"missing artifact: {name}")

    gate2_passed = False
    if checked.get("testing_report.json"):
        report = load_json_model(TestingReport, artifacts_dir / "testing_report.json")
        gate2_passed = report.gate2_passed
        if not gate2_passed:
            blocked.append("gate2_passed is false in testing_report.json")

    bundles_dir = profiler_bundles_dir or (artifacts_dir / "profiler_bundles")
    bundle_paths, _bundles = _load_optional_profiler_bundles(bundles_dir)
    if len(bundle_paths) < (config.min_profiler_runs if strict else 0):
        if strict and len(bundle_paths) < config.min_profiler_runs:
            blocked.append(
                f"profiler_bundles count {len(bundle_paths)} < min_profiler_runs {config.min_profiler_runs}"
            )

    ready = not blocked
    return OptimizationPreflight(
        ready=ready,
        blocked_reasons=blocked,
        gate2_passed=gate2_passed,
        profiler_bundle_paths=bundle_paths,
        artifact_paths_checked=checked,
    )


def write_preflight_json(preflight: OptimizationPreflight, out_path: Path) -> None:
    out_path.write_text(preflight.model_dump_json(indent=2), encoding="utf-8")


def load_stage_context(
    artifacts_dir: Path,
) -> tuple[TestingReport, BaselineReport, CodeMapGraph, list[ProfilerBundle]]:
    testing = load_json_model(TestingReport, artifacts_dir / "testing_report.json")
    baseline = load_json_model(BaselineReport, artifacts_dir / "baseline_report.json")
    code_map = load_json_model(CodeMapGraph, artifacts_dir / "code_map.json")
    _paths, bundles = _load_optional_profiler_bundles(artifacts_dir / "profiler_bundles")
    return testing, baseline, code_map, bundles


def read_profile_json(artifacts_dir: Path) -> dict:
    path = artifacts_dir / "profile.json"
    return json.loads(path.read_text(encoding="utf-8"))