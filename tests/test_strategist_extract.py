"""Tests for Test strategist Phase 1, part 1: function extraction."""
from helpers import write

from test_strategist.extract import extract_functions
from test_strategist.phase1_signals import signals_for_project

def test_finds_functions_and_methods(tmp_path):
    write(tmp_path, "app.py", "def a():\n    return 1\n\nclass C:\n    def m(self):\n        return 2\n")
    funcs, warnings = extract_functions(tmp_path, ["app.py"])
    assert {f.target for f in funcs} == {"app.py::a", "app.py::C.m"}
    assert warnings == []


def test_source_and_line_are_recorded(tmp_path):
    write(tmp_path, "app.py", "\n\ndef a():\n    return 42\n")
    (f,) = extract_functions(tmp_path, ["app.py"])[0]
    assert f.lineno == 3
    assert "return 42" in f.source


def test_syntax_error_gives_warning_not_crash(tmp_path):
    write(tmp_path, "bad.py", "def (:\n")
    write(tmp_path, "ok.py", "def f():\n    pass\n")
    funcs, warnings = extract_functions(tmp_path, ["bad.py", "ok.py"])
    assert [f.target for f in funcs] == ["ok.py::f"]
    assert any("bad.py" in w for w in warnings)


