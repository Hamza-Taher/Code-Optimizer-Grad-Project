"""Tests for Test strategist Phase 3: budget selection."""
from test_strategist import budget
from test_strategist.models import FunctionSignals, ScoredFunction, ScoredResult

BODY = "def f(x):\n    if x:\n        return 1\n    return 0\n"


def fn(name, risk, source=BODY, **signals):
    return ScoredFunction(target=f"a.py::{name}", file="a.py", lineno=1, source=source,
                          risk_score=risk, signals=FunctionSignals(**signals))


def names(functions, **cfg):
    plan = budget.select_targets(ScoredResult(root="x", functions=functions),
                                 budget.BudgetConfig(**cfg))
    return [i.target.split("::")[1] for i in plan.items]


def test_changed_function_is_guaranteed():
    assert names([fn("a", 0.9), fn("b", 0.1, changed=True)], max_targets=1) == ["b"]


def test_max_targets():
    assert names([fn("a", 0.9), fn("b", 0.5), fn("c", 0.1)], max_targets=2) == ["a", "b"]


def test_token_limit():
    assert names([fn("a", 0.9), fn("b", 0.5)], max_tokens=600) == ["a"]


def test_cost_cap():
    assert names([fn("a", 0.9), fn("b", 0.5)], price_per_1k_tokens=1.0, max_cost=0.6) == ["a"]


def test_top_k():
    assert names([fn("a", 0.2), fn("b", 0.8)], top_k=1) == ["b"]


def test_mock_strategy():
    assert budget.mock_strategy("def f(c):\n    subprocess.run(c)\n") == "mock subprocess calls"
    assert budget.mock_strategy(BODY) == "none"


def test_suggested_test_types():
    f = fn("a", 0.9, complexity=0.1, sensitivity=1.0)
    assert budget.test_types(f) == ["unit", "edge", "security"]


def test_empty_input_warns():
    plan = budget.select_targets(ScoredResult(root="x"))
    assert plan.items == [] and "No functions selected." in plan.warnings