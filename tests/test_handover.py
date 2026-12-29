"""Tests for the Strategist -> Test Writer handover fixes."""
import json
import shutil
import sys
import types
from pathlib import Path

import pytest

from test_strategist import phase1_signals
from test_strategist.budget import BudgetConfig, select_targets
from test_strategist.callees import callee_signatures, signature_of
from test_strategist.coverage_data import (branch_uncovered_score, missing_line_numbers,
                                           uncovered_for, uncovered_score)
from test_strategist.models import FunctionInfo, ScoredResult, ScoredFunction
from test_strategist.scoring import score_signals
from test_writer.kinds import CHARACTERIZATION, PROPERTY, SPEC, is_pure, plan_tasks

# ---------------------------------------------------------------- helpers
SRC = """def classify(n):
    if n < 0:
        return "neg"
    if n == 0:
        return "zero"
    return "pos"
"""   # def on line 1; if at 2, return 3, if 4, return 5, return 6


def fi(target, source, lineno=1):
    return FunctionInfo(target=target, file=target.split("::")[0], lineno=lineno, source=source)


# ---------------------------------------------------------------- gap 1: plan carries data
def test_plan_items_carry_writer_data():
    fn = ScoredFunction(target="pkg/a.py::classify", file="pkg/a.py", lineno=10, source=SRC,
                        missing_branches=["line 12 -> 13"], missing_lines=[13, 15],
                        callee_signatures=["def helper(x)  # pkg/a.py::helper"],
                        risk_score=0.7, risk_reasons=["x"])
    fn.signals.uncovered = 0.5
    scored = ScoredResult(root="/r", fingerprint="abc123", functions=[fn])
    plan = select_targets(scored, BudgetConfig())
    assert plan.fingerprint == "abc123"
    item = plan.items[0]
    assert item.source == SRC and item.lineno == 10 and item.uncovered == 0.5
    assert item.missing_branches == ["line 12 -> 13"] and item.missing_lines == [13, 15]
    assert item.callee_signatures == ["def helper(x)  # pkg/a.py::helper"]


def test_old_json_without_new_fields_still_loads():
    from test_strategist.models import StrategyPlan
    old = {"root": "/r", "items": [{"target": "a.py::f", "file": "a.py"}], "warnings": []}
    plan = StrategyPlan.model_validate(old)
    assert plan.items[0].source == "" and plan.fingerprint == ""


# ---------------------------------------------------------------- gap 2: callee signatures
def test_signature_of_function_and_method():
    assert signature_of("def f(a, b=1) -> int:\n    return a") == "def f(a, b=1) -> int"
    assert signature_of("    def m(self, x: str):\n        pass") == "def m(self, x: str)"
    assert signature_of("async def g(x):\n    pass") == "async def g(x)"
    assert signature_of("def broken(:") is None


def test_callee_signatures_found_and_self_ignored():
    fns = [fi("a.py::main", "def main(x):\n    y = helper(x, 2)\n    main(y)\n    return y"),
           fi("a.py::helper", "def helper(a, b):\n    return a + b")]
    res = callee_signatures(fns)
    assert res["a.py::main"] == ["def helper(a, b)  # a.py::helper"]
    assert res["a.py::helper"] == []


def test_ambiguous_names_are_skipped():
    fns = [fi("a.py::run", "def run():\n    get()")] + \
          [fi(f"m{i}.py::get", "def get():\n    return 1") for i in range(4)]
    assert callee_signatures(fns)["a.py::run"] == []


def test_callee_signatures_are_limited():
    names = [f"h{i}" for i in range(12)]
    caller = fi("a.py::big", "def big():\n" + "\n".join(f"    {n}()" for n in names))
    fns = [caller] + [fi(f"a.py::{n}", f"def {n}():\n    return 1") for n in names]
    assert len(callee_signatures(fns)["a.py::big"]) == 8


# ---------------------------------------------------------------- gap 4: branch-aware coverage
ALL_LINES_RUN_ONE_BRANCH_MISSING = {
    "missing_lines": [],
    "executed_branches": [[2, 3], [2, 4], [4, 5]],
    "missing_branches": [[4, 6]],
}


def test_branch_score_sees_what_line_score_misses():
    cov = ALL_LINES_RUN_ONE_BRANCH_MISSING
    assert uncovered_score(SRC, 1, cov) == 0.0                       # old: looks fully covered
    assert branch_uncovered_score(SRC, 1, cov) == pytest.approx(0.25)  # new: 1 of 4 branches missing


def test_no_branch_keys_falls_back_to_lines():
    cov = {"missing_lines": [5, 6]}
    assert uncovered_for(SRC, 1, cov) == uncovered_score(SRC, 1, cov)


def test_function_without_branches_falls_back_to_lines():
    src = "def f():\n    a = 1\n    b = 2\n    return a + b\n"
    cov = {"missing_lines": [3], "executed_branches": [], "missing_branches": []}
    assert uncovered_for(src, 1, cov) == pytest.approx(1 / 3)


def test_missing_file_data_means_fully_uncovered():
    assert uncovered_for(SRC, 1, {}) == 1.0


def test_missing_line_numbers():
    assert missing_line_numbers(SRC, 1, {"missing_lines": [3, 6, 99]}) == [3, 6]


# ---------------------------------------------------------------- phase 1 end to end
@pytest.fixture
def fake_repo(tmp_path, monkeypatch):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text(
        "def helper(a, b):\n    return a + b\n\n\n"
        "def classify(n):\n    if n < 0:\n        return helper(n, 0)\n    if n == 0:\n        return 0\n    return 1\n")
    p1 = types.SimpleNamespace(root=str(tmp_path), fingerprint="fp1")
    disc = types.SimpleNamespace(sub_projects=[types.SimpleNamespace(files=["pkg/a.py"])])
    monkeypatch.setattr(phase1_signals, "filter_repo", lambda root: p1)
    monkeypatch.setattr(phase1_signals, "discover", lambda p: disc)
    return tmp_path


def test_phase1_fills_new_fields_with_branch_coverage(fake_repo):
    cov = {"files": {"pkg\\a.py": {"missing_lines": [], "executed_branches": [[6, 7], [6, 8], [8, 9]],
                                   "missing_branches": [[8, 10]]}}}
    cov_path = fake_repo / "coverage.json"
    cov_path.write_text(json.dumps(cov))
    res = phase1_signals.signals_for_project(fake_repo, cov_path)
    by = {f.target: f for f in res.functions}
    c = by["pkg/a.py::classify"]
    assert c.signals.uncovered == pytest.approx(0.25)
    assert c.missing_branches == ["line 8 -> 10"]
    assert c.callee_signatures == ["def helper(a, b)  # pkg/a.py::helper"]


def test_whole_chain_reaches_the_plan(fake_repo, tmp_path):
    import run_strategist
    out = tmp_path / "out"
    plan = run_strategist.run(fake_repo, None, out, use_llm=False)
    for name in ("signals.json", "scored.json", "plan_draft.json", "test_plan.json"):
        assert (out / name).exists()
    item = next(i for i in plan.items if i.target.endswith("classify"))
    assert "def classify" in item.source and item.lineno == 5
    assert item.callee_signatures and plan.fingerprint == "fp1"


# ---------------------------------------------------------------- gap 3: kinds
def _item(source, types_=("unit",), branches=()):
    from test_strategist.models import PlanItem
    return PlanItem(target="a.py::f", file="a.py", source=source, test_types=list(types_),
                    missing_branches=list(branches))


def test_characterization_is_always_first():
    tasks = plan_tasks(_item(SRC, ("unit", "edge"), ["line 4 -> 6"]))
    assert tasks[0].kind == CHARACTERIZATION
    text = " ".join(tasks[0].instructions)
    assert "Boundary" in text and "line 4 -> 6" in text


def test_error_and_security_hints():
    t = plan_tasks(_item(SRC, ("error", "security")))[0]
    joined = " ".join(t.instructions)
    assert "pytest.raises" in joined and "Mock" in joined


def test_pure_function_gets_property_task():
    assert is_pure(SRC)
    assert [t.kind for t in plan_tasks(_item(SRC))] == [CHARACTERIZATION, PROPERTY]


@pytest.mark.parametrize("src", [
    "def f(x):\n    return open(x).read()",
    "def f(x):\n    import time\n    return time.time() + x",
    "def f(self, x):\n    self.total = x\n    return x",
    "def f():\n    return 1",
    "def f(x):\n    print(x)",
])
def test_impure_functions_get_no_property_task(src):
    assert not is_pure(src)
    assert [t.kind for t in plan_tasks(_item(src))] == [CHARACTERIZATION]


def test_spec_task_only_when_asked_and_documented():
    doc = 'def f(x):\n    """Return x doubled."""\n    return x * 2\n'
    assert SPEC not in [t.kind for t in plan_tasks(_item(doc))]
    spec = [t for t in plan_tasks(_item(doc), include_spec=True) if t.kind == SPEC]
    assert len(spec) == 1 and spec[0].flagged
    assert SPEC not in [t.kind for t in plan_tasks(_item(SRC), include_spec=True)]


# ---------------------------------------------------------------- gap 4: Step 0 really runs
@pytest.mark.skipif(shutil.which("pytest") is None and "pytest" not in sys.modules, reason="pytest missing")
def test_step0_produces_branch_coverage(tmp_path):
    import step0_coverage
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "mod.py").write_text(SRC)
    (repo / "tests" / "test_mod.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent.parent))\n"
        "from mod import classify\ndef test_neg():\n    assert classify(-1) == 'neg'\n")
    # a misleading repo config that Step 0 must ignore
    (repo / ".coveragerc").write_text("[run]\nsource = tests\n")
    res = step0_coverage.run_baseline_coverage(repo, tmp_path / "cov.json")
    assert res.ok, res.warnings
    data = json.loads((tmp_path / "cov.json").read_text())
    files = {k.replace("\\", "/"): v for k, v in data["files"].items()}
    assert "mod.py" in files and not any(k.startswith("tests/") for k in files)
    assert "executed_branches" in files["mod.py"] and files["mod.py"]["missing_branches"]
    assert uncovered_for(SRC, 1, files["mod.py"]) > 0
