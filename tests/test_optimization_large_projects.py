"""Large projects: endless tests, slow suites, and finding where the time really goes."""
import sys

import pytest
from helpers import write

from optimization.measurement import Baseline, best_share, measure_baseline
from optimization.measurement import tests_for as best_tests
from optimization.merge_report import to_markdown
from optimization.models import HotspotPlanItem, OptimizationReport
from optimization.optimizer import generate_candidates
from optimization.python_project import PythonProject
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import run_optimization_stage


@pytest.fixture
def project(tmp_path):
    def make(files):
        for name, text in files.items():
            write(tmp_path / "p", name, text)
        made = PythonProject(tmp_path / "p", python=sys.executable, timeout=60)
        opened.append(made)
        made.prepare()
        return made

    opened = []
    yield make
    for p in opened:
        p.close()


def test_endless_tests_are_left_out(project):
    p = project({"test_a.py": (
        "import time, pytest\n"
        "def test_loop():\n    while True:\n        try:\n            time.sleep(0.01)\n        except Exception:\n            pass\n"
        "@pytest.fixture\ndef endless():\n    while True:\n        pass\n"
        "def test_setup(endless):\n    pass\n"
        "def test_after():\n    assert True\n")})
    baseline = measure_baseline(p, OptimizationStageConfig(test_limit_s=1))
    assert baseline.passed == {"test_a.py::test_after"}
    assert p.skip == {"test_a.py::test_loop", "test_a.py::test_setup"}
    assert "test_loop" in p.warnings[0]


def test_a_test_stuck_in_c_code_does_not_end_the_run(project):
    p = project({
        "test_a.py": "import time\ndef test_before():\n    pass\ndef test_stuck():\n    time.sleep(50)\n",
        "test_b.py": "def test_after():\n    pass\n"})
    baseline = measure_baseline(p, OptimizationStageConfig(test_limit_s=1))
    assert baseline.passed == {"test_a.py::test_before", "test_b.py::test_after"}


def test_a_suite_longer_than_the_time_limit_is_used_in_part(project):
    p = project({"test_a.py": (
        "import time, pytest\n"
        "@pytest.fixture(scope='module')\ndef shared():\n    yield 1\n    open('closed.txt', 'w').close()\n"
        "@pytest.mark.parametrize('i', range(9))\ndef test_slow(i, shared):\n    time.sleep(0.5)\n")})
    p.timeout = 2
    baseline = measure_baseline(p)
    assert 2 <= len(baseline.passed) < 9
    assert "raise --timeout" in p.warnings[-1].lower()
    assert (p.cwd / "closed.txt").is_file()


def test_slow_suites_run_in_several_processes(project):
    clash = "import os, time\ndef test_{0}():\n    os.mkdir('taken')\n    time.sleep(1.5)\n    os.rmdir('taken')\n"
    p = project({
        "test_a.py": clash.format("a"), "test_b.py": clash.format("b"),
        "test_c.py": "from m import f\ndef test_c():\n    assert f() == 1\n",
        "m.py": "def f():\n    return 1\n"})
    expected = {"test_a.py::test_a", "test_b.py::test_b", "test_c.py::test_c"}
    p.workers = 3
    run = p.run_suite("run", expected=expected)
    assert run.passed == expected and run.parallel
    assert p._alone and "test_c.py" not in p._alone
    assert p.run_suite("run", expected=expected).passed == expected
    # A real failure is still a failure.
    p.write("m.py", "def f():\n    return 2\n")
    assert p.run_suite("run", expected=expected).passed == expected - {"test_c.py::test_c"}
    p.write("m.py", "def f():\n    return 1\n")
    profile = p.run_suite("profile", expected=expected)
    assert profile.functions["m.py:1:f"]["calls"] == 1


def test_own_time_excludes_the_functions_it_calls(project):
    p = project({
        "m.py": (
            "def outer():\n    return inner()\n"
            "def inner():\n    return sum(i * i for i in range(200000))\n"
            "class K:\n    def __init__(self, v):\n        self.v = v\n    def __eq__(self, o):\n        return self.v == o.v\n"
            "def find(items, x):\n    return x in items\n"),
        "test_m.py": (
            "from m import outer, find, K\ndef test_o():\n    assert outer()\n"
            "def test_f():\n    assert find([K(i) for i in range(20000)], K(19999))\n")})
    rows = {k.rpartition(":")[2]: v for k, v in p.probe("profile").functions.items() if k.startswith("m.py")}
    assert rows["outer"]["own"] < 0.1 * rows["outer"]["cum"]
    assert rows["inner"]["own"] > 0.9 * rows["inner"]["cum"]
    assert rows["find"]["own"] > 0.9 * rows["find"]["cum"]


def test_tests_that_show_the_function_best_come_first():
    baseline = Baseline(
        passed={"long", "focused"}, not_passed={}, durations={}, suite_seconds=1, collect_errors=[],
        tests_by_symbol={"f": {"long": 0.02, "focused": 0.015}}, own_by_symbol={"f": {"long": 0.02, "focused": 0.001}},
        profiled_durations={"long": 10.0, "focused": 0.02})
    assert best_tests(baseline, "f", OptimizationStageConfig()) == ["focused", "long"]
    assert best_share(baseline, "f", with_callees=True) == pytest.approx(0.75)
    assert best_share(baseline, "f", with_callees=False) == pytest.approx(0.05)


def test_the_summary_explains_what_was_not_improved(tmp_path):
    root = tmp_path / "repo"
    slow = "def {0}(a, b):\n    known = {1}\n    out = []\n    for x in a:\n        if x in known:\n            out.append(x)\n    return out\n"
    write(root, "requirements.txt", "")
    write(root, "m.py", slow.format("unused", "list(b)") + slow.format("unknown", "b.items") + "def busy(n):\n    t = 0\n    while n:\n        t ^= n\n        n -= 1\n    return t\n")
    write(root, "test_m.py", "from m import busy\ndef test_busy():\n    assert busy(400000) is not None\n")
    code, report = run_optimization_stage(repo_path=root, output_dir=tmp_path / "out", python=sys.executable)
    text = (tmp_path / "out" / "optimization_summary.md").read_text(encoding="utf-8")
    assert code == 0 and report.stage_stats["accepted"] == 0
    assert "| `m.py:busy` |" in text and "no known slow pattern" in text
    assert "tests do not measure" in text and "`m.py:unused`" in text
    assert "m.py:unknown" not in text  # it may be a set already


def test_reasons_fit_into_the_table():
    stats = {"hotspots_processed": 1, "tests_passing": 1, "changes": [],
             "rejected": [{"function": "sym_a.py:f", "tried": "x | y", "why": "no\nspeedup"}]}
    assert "| `a.py:f` | x \\| y | no speedup |" in to_markdown(OptimizationReport(stage_stats=stats), "")


def test_a_change_is_tagged_with_its_rule():
    source = "def fib(n):\n    return n if n < 2 else fib(n - 1) + fib(n - 2)\n"
    item = HotspotPlanItem(id="x", symbol_id="sym_m.py:fib")
    assert [c.strategy_tag for c in generate_candidates(item, source)] == ["cache"]
