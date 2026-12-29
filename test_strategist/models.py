"""models.py - data shapes for each Test strategist phase (pydantic, like the Repo Analyzer)."""
from __future__ import annotations
from pydantic import BaseModel, Field
# Phase 1 output: signals.json
class FunctionSignals(BaseModel):
    uncovered: float = 0.0     # 0..1, share of lines not covered by tests
    complexity: float = 0.0    # 0..1, normalized branch count
    fan_in: float = 0.0        # 0..1, how many functions call this one
    sensitivity: float = 0.0   # 0..1, eval/exec, files, network, subprocess
    changed: bool = False      # touched by the stage diff (optional input)
    impacted: bool = False     # calls changed code
class FunctionInfo(BaseModel):
    target: str                # "pkg/mod.py::func"
    file: str
    lineno: int
    source: str
    signals: FunctionSignals = Field(default_factory=FunctionSignals)
    callee_signatures: list[str] = Field(default_factory=list)
    missing_branches: list[str] = Field(default_factory=list)
    missing_lines: list[int] = Field(default_factory=list)   # absolute line numbers no test executed
class SignalsResult(BaseModel):
    root: str
    fingerprint: str = ""
    functions: list[FunctionInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
# Phase 2 output: scored.json (the handover to Phase 3)
class ScoredFunction(FunctionInfo):
    risk_score: float = 0.0
    risk_reasons: list[str] = Field(default_factory=list)
class ScoredResult(BaseModel):
    root: str
    fingerprint: str = ""
    functions: list[ScoredFunction] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    skipped_counts: dict[str, int] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
# Phase 3 output: plan_draft.json
class PlanItem(BaseModel):
    target: str
    file: str
    risk_reasons: list[str] = Field(default_factory=list)
    test_types: list[str] = Field(default_factory=list)   # e.g. "unit", "edge"
    mock_strategy: str = "none"
    # Handover data for the Test Writer (copied from scored.json so the Writer needs no join)
    lineno: int = 0
    source: str = ""
    uncovered: float = 0.0
    missing_branches: list[str] = Field(default_factory=list)
    missing_lines: list[int] = Field(default_factory=list)
    callee_signatures: list[str] = Field(default_factory=list)
class PlanDraft(BaseModel):
    root: str
    fingerprint: str = ""
    items: list[PlanItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
# Phase 4 output: test_plan.json (goes to the Test writer)
class EnrichedItem(PlanItem):
    key_scenarios: list[str] = Field(default_factory=list)
    dependency_plan: str = ""
    enriched: bool = False     # False = the LLM failed, so this is the draft item
class StrategyPlan(BaseModel):
    root: str
    fingerprint: str = ""
    items: list[EnrichedItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
