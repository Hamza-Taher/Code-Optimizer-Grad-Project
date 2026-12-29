"""Phase 5 tests. No Docker or LLM needed."""
import hashlib
import json

import pytest

from test_writer import phase5
from test_writer.examples import example_candidate, example_run_result
from test_writer.models import CandidateFile, PossibleBug


def data(root, **run_changes):
    candidates = CandidateFile(root=str(root / "repo"), candidates=[example_candidate()])
    return candidates, [example_run_result().model_copy(update=run_changes)]


def test_stages_verified_test_with_matching_hash(tmp_path):
    report = phase5.publish(*data(tmp_path), tmp_path / "out")
    entry = json.loads((tmp_path / "out" / "manifest.json").read_text(encoding="utf-8"))[0]
    content = (tmp_path / "out" / entry["file"]).read_bytes()
    assert hashlib.sha256(content).hexdigest() == entry["sha256"]
    assert report["success_rate"] == 1.0 and report["passed_first_attempt"] == 1


@pytest.mark.parametrize("changes", [
    {"outcome": "failed"},
    {"frozen_test_code": ""},
    {"frozen_test_code": "def test_x():\n    assert True\n"},     # does not match the candidate
    {"recorded_values": []},
    {"lint_issues": ["x"]},
    {"attempt": 2},                                               # no such candidate
])
def test_untrusted_results_are_not_staged(tmp_path, changes):
    report = phase5.publish(*data(tmp_path, **changes), tmp_path / "out")
    assert report["status"] == "no_verified_tests"
    assert not list((tmp_path / "out").glob("*.py"))


def test_highest_passing_attempt_wins(tmp_path):
    candidates, runs = data(tmp_path)
    candidates.candidates.append(example_candidate().model_copy(update={"attempt": 2}))
    runs.append(example_run_result().model_copy(update={"attempt": 2}))
    chosen, rejected = phase5.select_final(candidates, runs)
    assert [r.attempt for r in chosen.values()] == [2] and rejected == []


def test_possible_bugs_are_listed_once(tmp_path):
    bug = PossibleBug(target="pkg/a.py::classify", call="classify(None)", problem="raised TypeError")
    candidates, runs = data(tmp_path, outcome="error", possible_bugs=[bug])
    phase5.publish(candidates, runs * 2, tmp_path / "out")
    assert len(json.loads((tmp_path / "out" / "possible_bugs.json").read_text(encoding="utf-8"))) == 1


def test_refuses_non_empty_output(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "keep.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(FileExistsError):
        phase5.publish(*data(tmp_path), tmp_path / "out")


def test_refuses_output_inside_repository(tmp_path):
    with pytest.raises(ValueError):
        phase5.publish(*data(tmp_path), tmp_path / "repo" / "tests")
