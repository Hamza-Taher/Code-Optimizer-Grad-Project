"""Pydantic schemas for Stage 3 (Optimization). Schema version 1.0."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1.0"

ApproachTag = Literal[
    "cache",
    "vectorize",
    "lazy_eval",
    "io_batch",
    "algo_replace",
    "data_structure",
    "parallelism",
    "native_extension",
    "avoid_allocation",
]

EvidenceKind = Literal[
    "benchmark_median",
    "bootstrap_ci",
    "equivalence_hash",
    "test_suite",
    "regression_guard",
    "profiler_stability",
]

StopReason = Literal[
    "complete",
    "budget_exhausted",
    "no_eligible_hotspots",
    "plan_only",
    "preflight_blocked",
]


class BenchmarkKey(BaseModel):
    key: str
    description: str = ""


class ProfilerSymbolRow(BaseModel):
    symbol_id: str
    file_id: str = ""
    inclusive_pct: float
    sample_count: int = 0


class ProfilerBundle(BaseModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    symbols: list[ProfilerSymbolRow] = Field(default_factory=list)


class ProfilerEvidence(BaseModel):
    run_ids: list[str] = Field(default_factory=list)
    mean_inclusive_pct: float = 0.0
    cv: float = 0.0
    sample_count: int = 0
    stable: bool = True


class StableHotspotCandidate(BaseModel):
    symbol_id: str
    file_id: str
    mean_inclusive_pct: float
    cv: float
    sample_count: int
    deterministic_score: float = 0.0
    profiler_evidence: ProfilerEvidence | None = None


class CodeMapSymbol(BaseModel):
    symbol_id: str
    file_id: str
    fan_in: int = 0
    fan_out: int = 0
    cyclomatic_complexity: float = 1.0
    uncovered_branch_density: float = 0.0
    io_boundary: bool = False
    security_risk: float = 0.0
    test_proximity: float = 1.0
    excluded: bool = False
    exclude_reason: str = ""
    generated: bool = False
    syntax_error: bool = False
    skipped_path: bool = False


class CodeMapGraph(BaseModel):
    schema_version: str = SCHEMA_VERSION
    files: dict[str, str] = Field(default_factory=dict)
    symbols: dict[str, CodeMapSymbol] = Field(default_factory=dict)
    edges: list[tuple[str, str]] = Field(default_factory=list)


class BaselineTiming(BaseModel):
    key: str
    median_wall_s: float = 0.0
    share: float = 0.0


class BaselineReport(BaseModel):
    schema_version: str = SCHEMA_VERSION
    timings: list[BaselineTiming] = Field(default_factory=list)


class TestingReport(BaseModel):
    schema_version: str = SCHEMA_VERSION
    gate2_passed: bool = False
    test_command: str = ""
    ecosystem: str = "python"
    output_hashes: dict[str, str] = Field(default_factory=dict)


class HotspotPlanItem(BaseModel):
    id: str
    rank: int = 0
    symbol_id: str
    file_id: str = ""
    deterministic_score: float = 0.0
    profiler_evidence: list[ProfilerEvidence] = Field(default_factory=list)
    hypothesis: str = ""
    proposed_approaches: list[ApproachTag] = Field(default_factory=list)
    validation_benchmarks: list[BenchmarkKey] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    max_optimizer_attempts: int = 4
    budget_weight: float = 1.0
    requires_human_approval: bool = False


class HotspotPlan(BaseModel):
    schema_version: str = SCHEMA_VERSION
    global_budget: float = 10.0
    items: list[HotspotPlanItem] = Field(default_factory=list)
    stop_reason: StopReason = "complete"


class OptimizationPreflight(BaseModel):
    schema_version: str = SCHEMA_VERSION
    ready: bool = False
    blocked_reasons: list[str] = Field(default_factory=list)
    gate2_passed: bool = False
    profiler_bundle_paths: list[str] = Field(default_factory=list)
    artifact_paths_checked: dict[str, bool] = Field(default_factory=dict)


class StaticGateResult(BaseModel):
    passed: bool = True
    reasons: list[str] = Field(default_factory=list)


class PatchCandidate(BaseModel):
    id: str
    strategy_tag: ApproachTag = "algo_replace"
    diff: str = ""
    diff_hash: str = ""
    files_touched: list[str] = Field(default_factory=list)
    file_patches: dict[str, str] = Field(default_factory=dict)
    static_gates: StaticGateResult = Field(default_factory=StaticGateResult)
    build_ok: bool = False
    smoke_tests_ok: bool = False
    rationale: str = ""
    tests_passed: bool | None = None
    equivalence_ok: bool | None = None
    assumptions: list[str] = Field(default_factory=list)


class CandidateBatch(BaseModel):
    schema_version: str = SCHEMA_VERSION
    hotspot_id: str
    candidates: list[PatchCandidate] = Field(default_factory=list)
    generation_stats: dict[str, Any] = Field(default_factory=dict)
    empty_batch_reason: str | None = None


class BenchmarkIterationStats(BaseModel):
    benchmark_key: str
    baseline_median_s: float
    candidate_median_s: float
    speedup_median: float = 1.0
    p95_s: float | None = None
    ci_low: float = 1.0
    ci_high: float = 1.0
    warmup_discarded: int = 0
    measure_iterations: int = 0


class RegressionViolation(BaseModel):
    benchmark_key: str
    slowdown_ratio: float
    tolerance: float


class RejectReason(BaseModel):
    code: str
    message: str = ""
    llm_text: str | None = None


class EvidenceItem(BaseModel):
    kind: EvidenceKind
    summary: str


class Gate3CheckResult(BaseModel):
    passed: bool
    speedup_median: float = 1.0
    ci_low: float = 1.0
    ci_high: float = 1.0
    regression_violations: list[RegressionViolation] = Field(default_factory=list)
    primary_key: str = ""


class CriticVerdict(BaseModel):
    schema_version: str = SCHEMA_VERSION
    hotspot_id: str
    winner_candidate_id: str | None = None
    gate3_passed: bool = False
    speedup_median: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    equivalence_ok: bool = False
    tests_passed: bool = False
    regression_violations: list[RegressionViolation] = Field(default_factory=list)
    reject_reasons: list[RejectReason] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    supervisor_summary: str = ""
    benchmark_stats: list[BenchmarkIterationStats] = Field(default_factory=list)


class HotspotOutcome(BaseModel):
    hotspot_id: str
    accepted: bool = False
    verdict: CriticVerdict | None = None


class OptimizationReport(BaseModel):
    schema_version: str = SCHEMA_VERSION
    gate2_passed: bool = False
    gate3_summary: dict[str, bool] = Field(default_factory=dict)
    hotspot_outcomes: list[HotspotOutcome] = Field(default_factory=list)
    plan: HotspotPlan | None = None
    preflight: OptimizationPreflight | None = None
    stage_stats: dict[str, Any] = Field(default_factory=dict)


class RejectNarration(BaseModel):
    schema_version: str = SCHEMA_VERSION
    summary: str = ""


def load_json_model(model_cls: type[BaseModel], path: Path) -> BaseModel:
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    return model_cls.model_validate(data)
