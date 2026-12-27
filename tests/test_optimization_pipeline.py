"""Stage 3 from a bare repository to a verified patch, with no artifacts from other stages."""
import json
import sys

import pytest
from helpers import write

from optimization.gateway.router import ModelRouter
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import _apply_to_repo, run_optimization_stage

# max_profiler_cv=0 calls every profile unstable; hot functions must still be found.
FAST = OptimizationStageConfig(max_profiler_cv=0.0, benchmark_iterations=3, screening_iterations=2, benchmark_seconds=0.1)
SLOW = (
    "def common(a, b):\n    out = []\n    for x in a:\n        if x in b:  # keep me\n"
    "            out.append(x)\n    return out\n"
)
TEST = (
    "from shop.core import common\n\ndef test_common():\n"
    "    assert common(list(range(3000)), list(range(1500, 4500))) == list(range(1500, 3000))\n"
    "\ndef test_already_broken():\n    assert False\n"
)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    write(root, "requirements.txt", "")
    write(root, "shop/__init__.py", "")
    write(root, "shop/core.py", SLOW)
    write(root, "tests/test_core.py", TEST)
    return root


def optimize(repo, tmp_path, **kw):
    kw.setdefault("config", FAST)
    out = tmp_path / "out"
    code, report = run_optimization_stage(repo_path=repo, output_dir=out, python=sys.executable, **kw)
    return code, report, out


def test_speeds_up_a_repository_without_touching_it(repo, tmp_path):
    before = sorted(p.relative_to(repo) for p in repo.rglob("*"))
    code, report, out = optimize(repo, tmp_path)
    assert code == 0
    assert report.stage_stats["accepted"] == 1
    assert report.hotspot_outcomes[0].verdict.speedup_median > 3
    assert report.stage_stats["changes"][0]["function"] == "common"
    assert "b_lookup" in (out / "optimized.patch").read_text(encoding="utf-8")
    assert "hashable" in (out / "optimization_summary.md").read_text(encoding="utf-8")
    assert any("did not pass" in w for w in report.stage_stats["warnings"])
    assert (repo / "shop/core.py").read_text(encoding="utf-8") == SLOW
    assert sorted(p.relative_to(repo) for p in repo.rglob("*")) == before


def test_apply_refuses_files_that_changed_meanwhile(tmp_path):
    write(tmp_path, "a.py", "old\n")
    write(tmp_path, "b.py", "edited by the user\n")
    warnings = []
    assert not _apply_to_repo(tmp_path, {"a.py": "old\n", "b.py": "old\n"}, {"a.py": "new\n", "b.py": "new\n"}, warnings)
    assert (tmp_path / "a.py").read_text() == "old\n" and "b.py" in warnings[0]
    assert _apply_to_repo(tmp_path, {"a.py": "old\n"}, {"a.py": "new\n"}, warnings)
    assert (tmp_path / "a.py").read_text() == "new\n"


def test_wrong_and_slower_model_rewrites_are_rejected(tmp_path):
    root = tmp_path / "repo"
    write(root, "requirements.txt", "")
    write(root, "m.py", "def total(n):\n    t = 0\n    for i in range(n):\n        t += i * i\n    return t\n")
    # The test is weak on purpose: only the recorded return values can expose the wrong rewrite.
    write(root, "test_m.py", "from m import total\n\ndef test_total():\n    assert total(60000) > 0\n")
    wrong = "def total(n):\n    return 1"
    slower = "def total(n):\n    t = 0\n    for _ in range(2):\n        t = 0\n        for i in range(n):\n            t += i * i\n    return t"
    right = "def total(n):\n    return (n - 1) * n * (2 * n - 1) // 6"

    def model(versions):
        return ModelRouter(lambda task, _p: {"versions": versions} if task == "optimize_function" else None)

    _code, report, _out = optimize(root, tmp_path, router=model([wrong, slower, right]))
    verdict = report.hotspot_outcomes[0].verdict
    assert {r.code for r in verdict.reject_reasons} == {"equivalence_failed", "gate3_failed"}
    assert report.stage_stats["accepted"] == 1
    assert "// 6" in _out.joinpath("optimized.patch").read_text(encoding="utf-8")


def test_plan_only(repo, tmp_path):
    code, report, out = optimize(repo, tmp_path, plan_only=True)
    assert code == 0
    assert report.plan.items[0].symbol_id == "sym_shop/core.py:common"
    assert (out / "hotspot_plan.json").is_file()
    assert not (out / "optimized.patch").exists()


def test_security_code_needs_approval(repo, tmp_path):
    (repo / "shop/core.py").rename(repo / "shop/auth.py")
    write(repo, "tests/test_core.py", TEST.replace("shop.core", "shop.auth"))
    _code, report, _out = optimize(repo, tmp_path)
    assert report.stage_stats["needs_approval"] == ["sym_shop/auth.py:common"]
    assert report.stage_stats["hotspots_processed"] == 0


def test_blocked_without_tests(repo, tmp_path):
    write(repo, "tests/test_core.py", "")
    code, report, _out = optimize(repo, tmp_path)
    assert code == 1
    assert "no passing tests" in report.preflight.blocked_reasons[0]


def test_blocked_without_a_known_project(tmp_path):
    write(tmp_path / "x", "readme.txt", "")
    code, report, _out = optimize(tmp_path / "x", tmp_path)
    assert code == 1
    assert "no Python" in report.preflight.blocked_reasons[0]


def test_failed_testing_stage_still_blocks(repo, tmp_path):
    artifacts = tmp_path / "artifacts"
    write(artifacts, "testing_report.json", json.dumps({"gate2_passed": False}))
    code, _report, _out = optimize(repo, tmp_path, artifacts_dir=artifacts)
    assert code == 1
