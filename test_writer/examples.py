"""examples.py - small fake data for each contract, so A and B can work without waiting for each other.

All three examples are about the same function, so they chain:
    context pack  ->  candidate test  ->  run result

    py -m test_writer.examples            # writes test_writer/examples/*.json
"""
from __future__ import annotations

from pathlib import Path

from .kinds import CHARACTERIZATION, PROPERTY, WriterTask
from .models import (CandidateTest, ContextFile, ContextPack, ExistingTest, FrameworkInfo,
                     NeedsRecording, RecordedValue, RunResult, UsageExample)

TARGET = "pkg/a.py::classify"

SOURCE = (
    "def classify(n):\n"          # line 1
    "    if n < 0:\n"             # line 2
    "        return \"neg\"\n"    # line 3
    "    if n == 0:\n"            # line 4
    "        return \"zero\"\n"   # line 5
    "    return \"pos\"\n"        # line 6
)

EXISTING_TEST = ExistingTest(
    file="tests/test_a.py", name="test_classify_negative",
    source="def test_classify_negative():\n    assert classify(-1) == \"neg\"\n")


def example_context_file() -> ContextFile:
    pack = ContextPack(
        target=TARGET, file="pkg/a.py", module="pkg.a", qualname="classify", lineno=1,
        source=SOURCE, signature="def classify(n)", docstring="",
        test_types=["unit", "edge"], mock_strategy="none",
        key_scenarios=["negative number", "zero", "positive number"],
        dependency_plan="pure function; no mocks needed",
        uncovered=0.75, missing_lines=[4, 5, 6],
        missing_branches=["line 2 -> 4", "line 4 -> 5", "line 4 -> 6"],
        callee_signatures=[],
        tasks=[
            WriterTask(kind=CHARACTERIZATION, instructions=[
                "Boundary values (empty, zero, None where allowed, max/min) and every missing branch listed below.",
                "Uncovered branches to reach: line 2 -> 4, line 4 -> 5, line 4 -> 6"]),
            WriterTask(kind=PROPERTY, instructions=["Hypothesis property: never raises on valid input."]),
        ],
        usage_examples=[UsageExample(
            caller="pkg/a.py::report",
            snippet="def report(values):\n    return [classify(v) for v in values]")],
        existing_tests=[EXISTING_TEST],
        fixtures=[],
        style_examples=[EXISTING_TEST],
    )
    return ContextFile(root="/path/to/repo", fingerprint="demo123",
                       framework=FrameworkInfo(), packs=[pack], warnings=[])


def example_candidate() -> CandidateTest:
    return CandidateTest(
        target=TARGET, kind=CHARACTERIZATION, attempt=1, model="gemini-3.8-flash",
        llm_calls=1, tokens_in=850, tokens_out=210,
        imports=["from pkg.a import classify"],
        test_code=(
            "def test_classify_zero():\n"
            "    assert classify(0) == RECORD_1\n\n\n"
            "def test_classify_positive():\n"
            "    assert classify(7) == RECORD_2\n"),
        scenarios=["zero returns the zero label", "a positive number returns the positive label"],
        needs_recording=[
            NeedsRecording(name="RECORD_1", call="classify(0)", note="label for zero"),
            NeedsRecording(name="RECORD_2", call="classify(7)", note="label for positive"),
        ],
    )


def example_run_result() -> RunResult:
    return RunResult(
        target=TARGET, kind=CHARACTERIZATION, attempt=1, outcome="passed",
        frozen_test_code=(
            "from pkg.a import classify\n\n\n"
            "def test_classify_zero():\n"
            "    assert classify(0) == 'zero'\n\n\n"
            "def test_classify_positive():\n"
            "    assert classify(7) == 'pos'\n"),
        recorded_values=[
            RecordedValue(name="RECORD_1", call="classify(0)", value_repr="'zero'"),
            RecordedValue(name="RECORD_2", call="classify(7)", value_repr="'pos'"),
        ],
        possible_bugs=[], assertion_count=2, error="", duration_s=0.04,
        uncovered_before=0.75, uncovered_after=0.0, branches_hit=3,
        missing_lines_after=[], missing_branches_after=[],
    )


def write_examples(out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "context.json": example_context_file(),
        "candidate.json": example_candidate(),
        "run_result.json": example_run_result(),
    }
    paths = []
    for name, model in files.items():
        path = out / name
        path.write_text(model.model_dump_json(indent=2), encoding="utf-8")
        paths.append(path)
    return paths


if __name__ == "__main__":
    for p in write_examples(Path(__file__).parent / "examples"):
        print("wrote", p)
