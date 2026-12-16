"""Tests for Test strategist Phase 2: skipping and scoring."""
from test_strategist.models import FunctionInfo, FunctionSignals, SignalsResult
from test_strategist.scoring import ScoringConfig, score_signals

BODY = "def f(x):\n    if x:\n        return 1\n    return 0\n"


def fn(target="app.py::f", file="app.py", source=BODY, **signals):
    return FunctionInfo(target=target, file=file, lineno=1, source=source,
                        signals=FunctionSignals(**signals))


def run(*functions):
    return score_signals(SignalsResult(root="x", functions=list(functions)))


def test_test_files_are_skipped():
    r = run(fn(target="tests/test_a.py::t", file="tests/test_a.py", uncovered=1.0))
    assert r.functions == [] and r.skipped_counts == {"test_file": 1}


def test_trivial_functions_are_skipped():
    r = run(fn(source="def f():\n    return 1\n", uncovered=1.0))
    assert r.skipped_counts == {"trivial": 1}


def test_fully_covered_functions_are_skipped():
    r = run(fn(uncovered=0.0, complexity=0.5))
    assert r.skipped_counts == {"fully_covered": 1}


def test_sensitive_function_scores_higher_than_plain_one():
    r = run(fn(target="a.py::plain", uncovered=1.0),
            fn(target="a.py::risky", uncovered=1.0, sensitivity=1.0))
    assert [f.target for f in r.functions] == ["a.py::risky", "a.py::plain"]
    assert r.functions[0].risk_score > r.functions[1].risk_score


def test_reasons_are_written_out():
    r = run(fn(uncovered=1.0, sensitivity=1.0))
    reasons = " ".join(r.functions[0].risk_reasons)
    assert "uncovered" in reasons and "sensitive" in reasons


def test_scoring_is_deterministic():
    a = run(fn(uncovered=0.7, complexity=0.3))
    b = run(fn(uncovered=0.7, complexity=0.3))
    assert a.model_dump() == b.model_dump()


def test_score_never_exceeds_one():
    cfg = ScoringConfig(w_uncovered=1.0, w_complexity=1.0, w_fan_in=1.0, w_sensitivity=1.0)
    r = score_signals(SignalsResult(root="x", functions=[fn(uncovered=1, complexity=1, fan_in=1, sensitivity=1)]), cfg)
    assert r.functions[0].risk_score == 1.0


def test_empty_input_gives_warning():
    r = run()
    assert r.functions == [] and any("No functions" in w for w in r.warnings)