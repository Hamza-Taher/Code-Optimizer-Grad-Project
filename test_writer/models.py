"""models.py - the contracts between the Test Writer phases (pydantic, same style as test_strategist).

    Phase 1  ContextFile    (context.json)     one ContextPack per target
    Phase 2  CandidateTest  (candidate.json)   what the LLM wrote for one target
    Phase 3  RunResult      (run_result.json)  what happened when we checked and ran it

Person A owns ContextPack and CandidateTest. Person B owns RunResult.
Change a field here only after both of you agree: this file is the handover.

RECORD-THEN-FREEZE (how Phase 2 and Phase 3 talk to each other)
  The model never guesses a value it cannot derive. Where the test needs one, it writes a
  placeholder name in test_code (for example RECORD_1) and lists it in needs_recording with
  the call that produces it (for example "classify(-5)"). The runner executes that call in the
  sandbox, takes repr() of the real result, and replaces the placeholder with it. That
  becomes `frozen_test_code` in the RunResult.
"""
from __future__ import annotations

import ast
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .kinds import WriterTask

MAX_ERROR_CHARS = 2000   # errors sent back to the LLM for repair are truncated to this


# ===========================================================================
# Phase 1 output: context pack
# ===========================================================================
class FrameworkInfo(BaseModel):
    """The project's test framework and style, so generated tests look like the existing ones."""
    language: str = "python"
    name: str = "pytest"                 # pytest | unittest (others are out of scope for now)
    test_dir: str = "tests"
    file_pattern: str = "test_*.py"
    function_prefix: str = "test_"
    uses_fixtures: bool = False
    uses_parametrize: bool = False
    uses_mock: bool = False


class UsageExample(BaseModel):
    """A place where another function calls the target (at most 3 per target)."""
    caller: str                          # target-style name, e.g. "pkg/a.py::report"
    snippet: str


class ExistingTest(BaseModel):
    file: str
    name: str                            # e.g. "test_classify_negative"
    source: str


class FixtureInfo(BaseModel):
    name: str
    file: str = ""
    scope: str = "function"


class ContextPack(BaseModel):
    """Everything the LLM may see about one target. Nothing else is sent."""
    target: str                          # "<file>::<qualname>", same key as the Strategist plan
    file: str
    module: str = ""                     # dotted import path, e.g. "pkg.a"
    qualname: str = ""                   # e.g. "classify" or "Cache.get"
    lineno: int = 0
    source: str
    signature: str = ""                  # "def classify(n)"
    docstring: str = ""

    # from the Strategist plan (same names and types as PlanItem / EnrichedItem)
    test_types: list[str] = Field(default_factory=list)
    mock_strategy: str = "none"
    key_scenarios: list[str] = Field(default_factory=list)
    dependency_plan: str = ""
    uncovered: float = 0.0
    missing_lines: list[int] = Field(default_factory=list)
    missing_branches: list[str] = Field(default_factory=list)
    callee_signatures: list[str] = Field(default_factory=list)

    # collected by Phase 1
    tasks: list[WriterTask] = Field(default_factory=list)        # from kinds.plan_tasks()
    usage_examples: list[UsageExample] = Field(default_factory=list, max_length=3)
    existing_tests: list[ExistingTest] = Field(default_factory=list)
    fixtures: list[FixtureInfo] = Field(default_factory=list)
    style_examples: list[ExistingTest] = Field(default_factory=list, max_length=3)


class ContextFile(BaseModel):
    root: str
    fingerprint: str = ""
    framework: FrameworkInfo = Field(default_factory=FrameworkInfo)
    packs: list[ContextPack] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ===========================================================================
# Phase 2 output: candidate test
# ===========================================================================
class NeedsRecording(BaseModel):
    """A value the model cannot know. The runner computes it and freezes it into the test."""
    name: str                            # placeholder used in test_code, e.g. "RECORD_1"
    call: str                            # expression to run in the sandbox, e.g. "classify(-5)"
    note: str = ""

    @field_validator("name")
    @classmethod
    def _name_is_identifier(cls, v: str) -> str:
        if not v.isidentifier():
            raise ValueError(f"placeholder {v!r} must be a valid Python identifier")
        return v

    @field_validator("call")
    @classmethod
    def _call_is_expression(cls, v: str) -> str:
        try:
            ast.parse(v, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"call {v!r} is not a Python expression: {exc.msg}")
        return v


class LLMTestAnswer(BaseModel):
    """The structured-output schema sent to the LLM. This is exactly what it must return."""
    imports: list[str] = Field(default_factory=list)     # one import statement per entry
    test_code: str = Field(min_length=1)                 # test functions only, no imports
    scenarios: list[str] = Field(default_factory=list)   # what each test checks, in words
    needs_recording: list[NeedsRecording] = Field(default_factory=list)

    @field_validator("imports")
    @classmethod
    def _each_import_is_one_statement(cls, imports: list[str]) -> list[str]:
        for line in imports:
            try:
                nodes = ast.parse(line).body
            except SyntaxError as exc:
                raise ValueError(f"import {line!r} does not parse: {exc.msg}")
            if len(nodes) != 1 or not isinstance(nodes[0], (ast.Import, ast.ImportFrom)):
                raise ValueError(f"{line!r} must be exactly one import statement")
        return imports

    @model_validator(mode="after")
    def _placeholders_are_used(self):
        names = [r.name for r in self.needs_recording]
        if len(names) != len(set(names)):
            raise ValueError("needs_recording has duplicate placeholder names")
        for name in names:
            if name not in self.test_code:
                raise ValueError(f"placeholder {name} is listed in needs_recording but not used in test_code")
        return self


class CandidateTest(LLMTestAnswer):
    """The LLM answer plus the bookkeeping Phase 3 and Phase 4 need."""
    target: str
    kind: str = "characterization"       # characterization | property | spec (see kinds.py)
    flagged: bool = False                # True for spec tests
    attempt: int = Field(default=1, ge=1)  # 1 = first generation, 2..4 = repairs
    model: str = ""
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0


# ===========================================================================
# Phase 3 output: run result
# ===========================================================================
Outcome = Literal[
    "passed",                  # ran and passed alone
    "failed",                  # a frozen assertion failed
    "error",                   # exception, import error or collection error
    "timeout",
    "gate_rejected",           # AST gate or linter refused it; the test was never run
    "untestable_in_sandbox",   # cannot be isolated (needs a real network, database, ...)
]


class RecordedValue(BaseModel):
    name: str                            # the placeholder that was replaced
    call: str
    value_repr: str = ""                 # repr() of the real result; "" when the call raised
    raised: str = ""                     # exception type when the call raised
    suspicious: bool = False             # True: NOT frozen, sent to the possible-bugs list
    reason: str = ""


class PossibleBug(BaseModel):
    """A suspicious behaviour found while recording. For a human to read; never auto-fixed."""
    target: str
    call: str
    problem: str                         # e.g. "exception on a valid input"
    detail: str = ""


class RunResult(BaseModel):
    target: str
    kind: str = "characterization"
    attempt: int = Field(default=1, ge=1)
    outcome: Outcome

    # safety gate
    gate_violations: list[str] = Field(default_factory=list)   # e.g. "import subprocess", "call eval"
    lint_issues: list[str] = Field(default_factory=list)

    # record then freeze
    frozen_test_code: str = ""           # the full test file as it was run (imports + code)
    recorded_values: list[RecordedValue] = Field(default_factory=list)
    possible_bugs: list[PossibleBug] = Field(default_factory=list)
    assertion_count: int = 0

    # execution
    error: str = ""                      # truncated; this is what goes back to the LLM
    duration_s: float = 0.0

    # coverage on the target only (same meaning as ScoredFunction.signals.uncovered)
    uncovered_before: float = 1.0
    uncovered_after: float | None = None   # None when the test did not run
    branches_hit: int = 0                  # previously missing branches this test reached
    missing_lines_after: list[int] = Field(default_factory=list)
    missing_branches_after: list[str] = Field(default_factory=list)

    @field_validator("error")
    @classmethod
    def _truncate_error(cls, v: str) -> str:
        return v if len(v) <= MAX_ERROR_CHARS else v[:MAX_ERROR_CHARS] + "\n...[truncated]"

    @property
    def coverage_improved(self) -> bool:
        return self.uncovered_after is not None and self.uncovered_after < self.uncovered_before


# ===========================================================================
# Phase 2 output file: all candidates of one run
# ===========================================================================
class GenerationFailure(BaseModel):
    """A target the LLM could not produce a valid test for (kept so metrics can count it)."""
    target: str
    kind: str = "characterization"
    error: str = ""
    llm_calls: int = 0


class CandidateFile(BaseModel):
    root: str
    fingerprint: str = ""
    model: str = ""
    candidates: list[CandidateTest] = Field(default_factory=list)
    failures: list[GenerationFailure] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)