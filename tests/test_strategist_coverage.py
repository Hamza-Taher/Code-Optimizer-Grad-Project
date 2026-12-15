"""Tests for the uncovered signal."""
from test_strategist.coverage_data import missing_branch_labels, uncovered_score

RISKY = "def risky(x):\n    if x:\n        return eval(x)\n    return 0\n"
FILE_COV = {"missing_lines": [5, 6, 7], "missing_branches": [[5, 6], [5, 7]]}


def test_fully_uncovered_function():
    assert uncovered_score(RISKY, 4, FILE_COV) == 1.0


def test_fully_covered_function():
    add = "def add(a, b):\n    return a + b\n"
    assert uncovered_score(add, 1, FILE_COV) == 0.0


def test_partly_covered_function():
    cov = {"missing_lines": [6]}
    assert 0.0 < uncovered_score(RISKY, 4, cov) < 1.0


def test_no_coverage_data_means_uncovered():
    assert uncovered_score(RISKY, 4, {}) == 1.0


def test_missing_branches_are_reported():
    assert missing_branch_labels(RISKY, 4, FILE_COV) == ["line 5 -> 6", "line 5 -> 7"]