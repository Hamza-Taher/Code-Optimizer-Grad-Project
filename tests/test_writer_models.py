"""Phase 0 tests: the Test Writer contracts and their fake examples."""
import json

import pytest
from pydantic import ValidationError

from test_strategist.models import EnrichedItem
from test_writer.examples import (TARGET, example_candidate, example_context_file,
                                  example_run_result, write_examples)
from test_writer.models import (MAX_ERROR_CHARS, CandidateTest, ContextFile, ContextPack,
                                LLMTestAnswer, NeedsRecording, RunResult, UsageExample)


# ---------------------------------------------------------------- the examples
def test_examples_validate_and_chain_on_one_target():
    ctx, cand, res = example_context_file(), example_candidate(), example_run_result()
    assert ctx.packs[0].target == cand.target == res.target == TARGET


@pytest.mark.parametrize("make,model", [
    (example_context_file, ContextFile),
    (example_candidate, CandidateTest),
    (example_run_result, RunResult),
])
def test_json_round_trip_is_lossless(make, model):
    original = make()
    assert model.model_validate_json(original.model_dump_json()) == original


def test_write_examples_creates_valid_files(tmp_path):
    paths = write_examples(tmp_path)
    assert {p.name for p in paths} == {"context.json", "candidate.json", "run_result.json"}
    ContextFile.model_validate_json((tmp_path / "context.json").read_text())
    CandidateTest.model_validate_json((tmp_path / "candidate.json").read_text())
    RunResult.model_validate_json((tmp_path / "run_result.json").read_text())


def test_example_numbers_are_consistent():
    pack = example_context_file().packs[0]
    res = example_run_result()
    assert res.uncovered_before == pack.uncovered
    assert res.branches_hit == len(pack.missing_branches)   # the example test reaches every missing branch
    assert res.coverage_improved


# ---------------------------------------------------------------- compatibility with the Strategist
def test_shared_fields_have_the_same_names_and_types_as_the_plan():
    shared = ["target", "file", "lineno", "source", "test_types", "mock_strategy", "key_scenarios",
              "dependency_plan", "uncovered", "missing_lines", "missing_branches", "callee_signatures"]
    for name in shared:
        assert name in EnrichedItem.model_fields and name in ContextPack.model_fields, name
        assert EnrichedItem.model_fields[name].annotation == ContextPack.model_fields[name].annotation, name


def test_a_plan_item_can_seed_a_context_pack():
    item = EnrichedItem(target="pkg/a.py::f", file="pkg/a.py", lineno=3, source="def f(x):\n    return x\n",
                        test_types=["unit"], missing_lines=[4], callee_signatures=["def g()  # pkg/a.py::g"],
                        key_scenarios=["x"], enriched=True)
    data = {k: v for k, v in item.model_dump().items() if k in ContextPack.model_fields}
    pack = ContextPack(**data)
    assert pack.target == "pkg/a.py::f" and pack.missing_lines == [4]


def test_old_style_minimal_context_pack_is_enough():
    pack = ContextPack(target="a.py::f", file="a.py", source="def f():\n    pass\n")
    assert pack.tasks == [] and pack.usage_examples == [] and pack.mock_strategy == "none"


def test_at_most_three_usage_and_style_examples():
    ex = [UsageExample(caller=f"a.py::c{i}", snippet="f()") for i in range(4)]
    with pytest.raises(ValidationError):
        ContextPack(target="a.py::f", file="a.py", source="x", usage_examples=ex)


# ---------------------------------------------------------------- Phase 2 contract (what the LLM returns)
def test_llm_answer_parses_from_plain_json():
    raw = json.dumps({"imports": ["import pytest"], "test_code": "def test_x():\n    assert 1",
                      "scenarios": ["x"], "needs_recording": []})
    assert LLMTestAnswer.model_validate_json(raw).imports == ["import pytest"]


def test_empty_test_code_is_rejected():
    with pytest.raises(ValidationError):
        LLMTestAnswer(test_code="")


@pytest.mark.parametrize("bad_import", [
    "import os; import sys",       # two statements
    "x = 1",                       # not an import
    "from import",                 # does not parse
])
def test_bad_import_lines_are_rejected(bad_import):
    with pytest.raises(ValidationError):
        LLMTestAnswer(imports=[bad_import], test_code="def test_x():\n    pass")


def test_placeholder_must_appear_in_test_code():
    with pytest.raises(ValidationError, match="not used in test_code"):
        LLMTestAnswer(test_code="def test_x():\n    assert 1",
                      needs_recording=[NeedsRecording(name="RECORD_1", call="f(1)")])


def test_duplicate_placeholders_are_rejected():
    with pytest.raises(ValidationError, match="duplicate"):
        LLMTestAnswer(test_code="def test_x():\n    assert f(1) == RECORD_1",
                      needs_recording=[NeedsRecording(name="RECORD_1", call="f(1)"),
                                       NeedsRecording(name="RECORD_1", call="f(2)")])


def test_recording_name_and_call_are_validated():
    with pytest.raises(ValidationError):
        NeedsRecording(name="not valid", call="f(1)")
    with pytest.raises(ValidationError):
        NeedsRecording(name="RECORD_1", call="f(1")


def test_candidate_attempt_starts_at_one():
    with pytest.raises(ValidationError):
        CandidateTest(target="a.py::f", test_code="def test_x():\n    pass", attempt=0)


# ---------------------------------------------------------------- Phase 3 contract
def test_unknown_outcome_is_rejected():
    with pytest.raises(ValidationError):
        RunResult(target="a.py::f", outcome="maybe")


def test_long_errors_are_truncated_for_the_repair_prompt():
    res = RunResult(target="a.py::f", outcome="error", error="x" * 10_000)
    assert len(res.error) < MAX_ERROR_CHARS + 50 and res.error.endswith("[truncated]")


def test_run_that_never_executed_has_no_coverage_gain():
    res = RunResult(target="a.py::f", outcome="gate_rejected", gate_violations=["import subprocess"])
    assert res.uncovered_after is None and not res.coverage_improved
