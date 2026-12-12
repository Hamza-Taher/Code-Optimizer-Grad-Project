import json
from pathlib import Path

import pytest
from helpers import write

from optimization.code_intelligence import build_code_map
from optimization.models import BaselineReport, BaselineTiming, ProfilerBundle, ProfilerSymbolRow
from optimization.models import TestingReport as StageTestingReport
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import run_optimization_stage


def _write_sample_repo(root: Path) -> None:
    write(
        root,
        "app/slow.py",
        "def sum_range(data):\n"
        "    total = 0\n"
        "    for i in range(len(data)):\n"
        "        total += data[i]\n"
        "    return total\n",
    )
    write(
        root,
        "tests/test_slow.py",
        "from app.slow import sum_range\n\ndef test_sum():\n    assert sum_range([1, 2, 3]) == 6\n",
    )
    write(root, "requirements.txt", "")
    write(root, "app/__init__.py", "")
    write(root, "pyproject.toml", "[project]\nname='sample'\n")
    write(root, "pytest.ini", "[pytest]\npythonpath = .\n")


def _write_artifacts(artifacts: Path, bundles: list[ProfilerBundle]) -> None:
    testing = StageTestingReport(gate2_passed=True, ecosystem="python", test_command="pytest")
    baseline = BaselineReport(
        timings=[BaselineTiming(key="sym_slow.py:sum_range", median_wall_s=0.5, share=1.0)]
    )
    (artifacts / "testing_report.json").write_text(testing.model_dump_json(indent=2), encoding="utf-8")
    (artifacts / "baseline_report.json").write_text(baseline.model_dump_json(indent=2), encoding="utf-8")
    (artifacts / "profile.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "handoff": {"ready": True, "runnable_sub_projects": [""]},
                "sub_projects": [
                    {
                        "id": "root",
                        "path": "",
                        "languages": {"Python": 2},
                        "manifests": ["pyproject.toml"],
                        "install_commands": [],
                        "test_commands": ["pytest"],
                        "verification": {"status": "verified"},
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    bdir = artifacts / "profiler_bundles"
    bdir.mkdir(parents=True, exist_ok=True)
    for i, b in enumerate(bundles):
        (bdir / f"run{i}.json").write_text(b.model_dump_json(indent=2), encoding="utf-8")


@pytest.fixture
def sample_layout(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _write_sample_repo(repo)
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    bundles = [
        ProfilerBundle(
            run_id="r1",
            symbols=[
                ProfilerSymbolRow(
                    symbol_id="sym_slow.py:sum_range",
                    file_id="f1",
                    inclusive_pct=55.0,
                    sample_count=100,
                )
            ],
        ),
        ProfilerBundle(
            run_id="r2",
            symbols=[
                ProfilerSymbolRow(
                    symbol_id="sym_slow.py:sum_range",
                    file_id="f1",
                    inclusive_pct=57.0,
                    sample_count=110,
                )
            ],
        ),
    ]
    graph = build_code_map(repo)
    (artifacts / "code_map.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    _write_artifacts(artifacts, bundles)
    return repo, artifacts


def test_plan_only_produces_hotspot_plan(sample_layout):
    repo, artifacts = sample_layout
    code, report = run_optimization_stage(
        artifacts,
        repo_path=repo,
        plan_only=True,
        config=OptimizationStageConfig(top_k=3),
    )
    assert code == 0
    assert report.plan is not None
    assert report.plan.items
    assert (artifacts / "hotspot_plan.json").is_file()


def test_full_stage_runs_without_error(sample_layout, monkeypatch):
    repo, artifacts = sample_layout

    def fast_samples(*_a, **_k):
        return [0.10, 0.09]

    monkeypatch.setattr(
        "optimization.stage_runner.get_adapter",
        lambda eco: __import__(
            "optimization.sandbox.adapters.python", fromlist=["PythonAdapter"]
        ).PythonAdapter(),
    )
    monkeypatch.setattr(
        "optimization.sandbox.adapters.python.PythonAdapter.measure_benchmark_samples",
        lambda *a, **k: fast_samples(),
    )

    code, report = run_optimization_stage(
        artifacts,
        repo_path=repo,
        config=OptimizationStageConfig(
            top_k=1,
            default_n_candidates=2,
            benchmark_iterations=2,
            benchmark_warmup=0,
            min_profiler_runs=2,
        ),
        skip_human_approval=True,
    )
    assert code == 0
    assert report.plan is not None
    assert (artifacts / "optimization_report.json").is_file()