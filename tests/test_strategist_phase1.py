"""Tests for Test strategist Phase 1 as a whole."""
import json
from helpers import write

from test_strategist.phase1_signals import signals_for_project


def test_project_signals_end_to_end(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "app.py", "def safe():\n    return 1\n\ndef risky(s):\n    if s:\n        return eval(s)\n")
    result = signals_for_project(tmp_path)
    by_name = {f.target: f for f in result.functions}
    assert set(by_name) == {"app.py::safe", "app.py::risky"}
    assert by_name["app.py::safe"].signals.sensitivity == 0.0
    assert by_name["app.py::risky"].signals.sensitivity == 1.0
    assert by_name["app.py::risky"].signals.complexity > by_name["app.py::safe"].signals.complexity
    assert result.fingerprint != ""

def test_fan_in_is_filled_in_end_to_end(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "app.py", "def helper():\n    return 1\n\ndef a():\n    return helper()\n\ndef b():\n    return helper()\n")
    by_name = {f.target: f for f in signals_for_project(tmp_path).functions}
    assert by_name["app.py::helper"].signals.fan_in > 0.0
    assert by_name["app.py::a"].signals.fan_in == 0.0



def test_coverage_file_fills_uncovered(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "app.py", "def add(a, b):\n    return a + b\n\ndef risky(x):\n    if x:\n        return eval(x)\n    return 0\n")
    cov = {"files": {"app.py": {"missing_lines": [5, 6, 7], "missing_branches": [[5, 6], [5, 7]]}}}
    cov_path = tmp_path / "coverage.json"
    cov_path.write_text(json.dumps(cov), encoding="utf-8")
    by_name = {f.target: f for f in signals_for_project(tmp_path, cov_path).functions}
    assert by_name["app.py::add"].signals.uncovered == 0.0
    assert by_name["app.py::risky"].signals.uncovered == 1.0
    assert by_name["app.py::risky"].missing_branches == ["line 5 -> 6", "line 5 -> 7"]


def test_no_coverage_file_warns_and_assumes_uncovered(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "app.py", "def f():\n    return 1\n")
    result = signals_for_project(tmp_path)
    assert result.functions[0].signals.uncovered == 1.0
    assert any("No coverage file" in w for w in result.warnings)    