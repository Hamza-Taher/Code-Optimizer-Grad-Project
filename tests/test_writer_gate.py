"""Phase 3 tests. No Docker or LLM needed, except the last test (skipped without the image)."""
import json
import shutil
import subprocess
import sys

import pytest

from test_writer import phase3
from test_writer.examples import example_candidate, example_context_file


def pack(**changes):
    return example_context_file().packs[0].model_copy(update=changes)


def candidate(code=None, **changes):
    c = example_candidate()
    if code is not None:
        changes.update(test_code=code, needs_recording=[])
    return c.model_copy(update=changes)


def test_gate_accepts_the_example():
    assert phase3.gate(candidate(), pack()) == []


def test_gate_accepts_raises_without_assert():
    code = "def test_classify_bad():\n    with pytest.raises(TypeError):\n        classify(None)\n"
    c = candidate(code, imports=["import pytest", "from pkg.a import classify"])
    assert phase3.gate(c, pack()) == []


@pytest.mark.parametrize("imports", [["from unittest import mock"], ["from unittest.mock import patch"]])
def test_gate_accepts_mock_imports(imports):
    assert phase3.gate(candidate(imports=["from pkg.a import classify", *imports]), pack()) == []


@pytest.mark.parametrize("imports", [["import os"], ["from pkg.a import os"], ["from pkg.a import *"]])
def test_gate_rejects_bad_imports(imports):
    assert phase3.gate(candidate(imports=imports), pack())


@pytest.mark.parametrize("body", [
    "assert True",
    "assert classify.__globals__",
    "pytest.skip('x')\n    assert classify(1)",
    "assert eval('classify(1)')",
    "assert 1 == 1",                                       # never uses the target
    "with patch('pkg.a.classify'):\n        assert classify(1)",
])
def test_gate_rejects(body):
    assert phase3.gate(candidate(f"def test_classify_x():\n    {body}\n"), pack())


@pytest.mark.parametrize("qualname,call,ok", [
    ("classify", "classify(-1)", True),
    ("classify", "classify(x)", False),
    ("classify", "other(1)", False),
    ("classify", "classify(1).upper()", False),
    ("Cache.get", "Cache(10).get('a')", True),
    ("Cache.get", "Cache.get('a')", True),
    ("Cache.get", "get('a')", False),
    ("Cache.__init__", "Cache(1)", True),
])
def test_recording_call(qualname, call, ok):
    assert phase3.recording_call(call, pack(qualname=qualname)) is ok


def test_freeze_handles_non_ascii_and_leaves_strings_alone():
    code = 'def test_x():\n    assert ("é RECORD_1", f()) == ("é RECORD_1", RECORD_1)\n'
    assert phase3.freeze(code, {"RECORD_1": "'ü'"}).endswith('== ("é RECORD_1", \'ü\')\n')


def fake_sandbox(records=None, second=None, test=None):
    """Stands in for Docker: two record replies, then one test reply."""
    first = records or {"RECORD_1": {"value": "'zero'"}, "RECORD_2": {"value": "'pos'"}}
    passed = {"exit": 0, "output": "", "passed": 2, "skipped": 0, "failures": [], "coverage": {
        "files": {"/repo/pkg/a.py": {"missing_lines": [], "missing_branches": []}}}}
    replies = [first, second or first]

    def run(root, job, **kwargs):
        data = {"records": replies.pop(0)} if job["mode"] == "record" else {**passed, **(test or {})}
        return {"status": "ok", "data": data, "duration": 0.1}
    return run


def test_passed_result_has_frozen_code_and_coverage(tmp_path):
    r = phase3.run_one(candidate(), pack(), tmp_path, sandbox_fn=fake_sandbox())
    assert r.outcome == "passed"
    assert "== 'zero'" in r.frozen_test_code and "RECORD_" not in r.frozen_test_code
    assert (r.assertion_count, r.uncovered_after, r.branches_hit) == (2, 0.0, 3)
    assert r.coverage_improved


def test_raising_call_is_reported_not_frozen(tmp_path):
    records = {"RECORD_1": {"raised": "KeyError", "detail": "0"}, "RECORD_2": {"value": "'pos'"}}
    r = phase3.run_one(candidate(), pack(), tmp_path, sandbox_fn=fake_sandbox(records))
    assert r.outcome == "error" and r.possible_bugs[0].problem == "raised KeyError"
    assert r.frozen_test_code == ""


def test_unstable_value_is_not_frozen(tmp_path):
    second = {"RECORD_1": {"value": "'other'"}, "RECORD_2": {"value": "'pos'"}}
    r = phase3.run_one(candidate(), pack(), tmp_path, sandbox_fn=fake_sandbox(second=second))
    assert r.outcome == "error" and r.recorded_values[0].suspicious


@pytest.mark.parametrize("message,output,outcome", [
    ("AssertionError: assert 1 == 2", "", "failed"),
    ("TypeError: bad", "", "error"),
    ("x", "ModuleNotFoundError: No module named 'x'", "untestable_in_sandbox"),
])
def test_outcomes(tmp_path, message, output, outcome):
    test = {"exit": 1, "output": output, "failures": [{"tag": "failure", "message": message}]}
    r = phase3.run_one(candidate(), pack(), tmp_path, sandbox_fn=fake_sandbox(test=test))
    assert r.outcome == outcome and r.uncovered_after is None


def test_harness_records_methods_and_errors(tmp_path):
    """Runs the harness on the host against trusted fixture code written here."""
    (tmp_path / "demo_mod.py").write_text(
        "class Box:\n    def __init__(self, n): self.n = n\n"
        "    def add(self, k): return self.n + k\n", encoding="utf-8")
    (tmp_path / "harness.py").write_text(phase3.HARNESS, encoding="utf-8")
    calls = {"A": "Box(1).add(2)", "B": "Box(1).add('x')", "C": "Box(1)"}
    (tmp_path / "job.json").write_text(json.dumps({"mode": "record", "module": "demo_mod", "records": [
        {"name": k, "call": v} for k, v in calls.items()]}), encoding="utf-8")
    subprocess.run([sys.executable, str(tmp_path / "harness.py")], cwd=tmp_path, check=True, timeout=30)
    records = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))["records"]
    assert records["A"] == {"value": "3"}
    assert records["B"]["raised"] == "TypeError"
    assert "problem" in records["C"]


def _image_ready():
    return bool(shutil.which("docker")) and subprocess.run(
        ["docker", "image", "inspect", phase3.IMAGE], capture_output=True).returncode == 0


@pytest.mark.skipif(not _image_ready(), reason="Docker sandbox image not available")
def test_real_sandbox_end_to_end(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "pkg" / "a.py").write_text(example_context_file().packs[0].source, encoding="utf-8")
    r = phase3.run_one(example_candidate(), pack(), tmp_path)
    assert r.outcome == "passed", r.error
    assert r.uncovered_after is not None and r.coverage_improved
