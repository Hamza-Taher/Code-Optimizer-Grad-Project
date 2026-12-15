"""Tests for Test strategist Phase 1, part 2: signals."""
from test_strategist.signals import COMPLEXITY_CAP, complexity_score
from test_strategist.signals import COMPLEXITY_CAP, complexity_score, sensitivity_score
from test_strategist.signals import (
    COMPLEXITY_CAP, FAN_IN_CAP, complexity_score, fan_in_scores, sensitivity_score,
)

def test_straight_line_function_has_zero_complexity():
    assert complexity_score("def f():\n    return 1\n") == 0.0


def test_branches_increase_complexity():
    src = "def f(x):\n    if x:\n        return 1\n    for i in x:\n        pass\n"
    assert complexity_score(src) == 2 / COMPLEXITY_CAP


def test_boolean_operators_count():
    src = "def f(a, b, c):\n    return a and b and c\n"
    assert complexity_score(src) == 2 / COMPLEXITY_CAP


def test_complexity_is_capped_at_one():
    body = "".join(f"    if x == {i}:\n        pass\n" for i in range(30))
    assert complexity_score(f"def f(x):\n{body}") == 1.0


def test_indented_method_source_still_works():
    src = "    def m(self, x):\n        if x:\n            return 1\n"
    assert complexity_score(src) == 1 / COMPLEXITY_CAP


def test_broken_source_gives_zero_not_crash():
    assert complexity_score("def (:") == 0.0




def test_plain_function_is_not_sensitive():
    assert sensitivity_score("def f(x):\n    return x + 1\n") == 0.0


def test_eval_is_most_sensitive():
    assert sensitivity_score("def f(s):\n    return eval(s)\n") == 1.0


def test_open_is_moderately_sensitive():
    assert 0.0 < sensitivity_score("def f(p):\n    return open(p).read()\n") < 1.0


def test_attribute_calls_are_detected():
    assert sensitivity_score("def f(c):\n    return subprocess.run(c)\n") == 0.6    



def test_function_called_by_others_has_fan_in():
    sources = {
        "a.py::helper": "def helper():\n    return 1\n",
        "a.py::one": "def one():\n    return helper()\n",
        "a.py::two": "def two():\n    return helper()\n",
    }
    scores = fan_in_scores(sources)
    assert scores["a.py::helper"] == 2 / FAN_IN_CAP
    assert scores["a.py::one"] == 0.0


def test_self_calls_are_ignored():
    sources = {"a.py::rec": "def rec(n):\n    return rec(n - 1)\n"}
    assert fan_in_scores(sources)["a.py::rec"] == 0.0


def test_methods_are_matched_by_short_name():
    sources = {
        "a.py::C.save": "    def save(self):\n        pass\n",
        "a.py::run": "def run(c):\n    c.save()\n",
    }
    assert fan_in_scores(sources)["a.py::C.save"] == 1 / FAN_IN_CAP


def test_fan_in_is_capped_at_one():
    sources = {"a.py::core": "def core():\n    pass\n"}
    for i in range(10):
        sources[f"a.py::f{i}"] = f"def f{i}():\n    core()\n"
    assert fan_in_scores(sources)["a.py::core"] == 1.0