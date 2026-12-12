"""O1-C hotspot plan validation and export rules."""

from __future__ import annotations

from optimization.models import (
    BaselineReport,
    BenchmarkKey,
    CodeMapGraph,
    HotspotPlan,
    HotspotPlanItem,
    StopReason,
)
from optimization.stage_config import OptimizationStageConfig

RISK_HUMAN_THRESHOLD = 0.7


class PlanValidationError(Exception):
    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("; ".join(issues))


def _baseline_keys(baseline: BaselineReport) -> set[str]:
    return {t.key for t in baseline.timings}


def attach_default_benchmarks(
    items: list[HotspotPlanItem],
    baseline: BaselineReport,
) -> list[HotspotPlanItem]:
    keys = _baseline_keys(baseline)
    updated: list[HotspotPlanItem] = []
    for item in items:
        benches = list(item.validation_benchmarks)
        if not benches:
            candidate = item.symbol_id if item.symbol_id in keys else next(iter(keys), None)
            if candidate:
                benches = [BenchmarkKey(key=candidate)]
        updated.append(item.model_copy(update={"validation_benchmarks": benches}))
    return updated


def validate_plan_items(
    items: list[HotspotPlanItem],
    baseline: BaselineReport,
    graph: CodeMapGraph,
    config: OptimizationStageConfig,
) -> tuple[list[HotspotPlanItem], list[str]]:
    """Validate and normalize items. Returns (items, warnings)."""
    issues: list[str] = []
    warnings: list[str] = []
    baseline_keys = _baseline_keys(baseline)

    seen_symbols: set[str] = set()
    cleaned: list[HotspotPlanItem] = []
    for item in items:
        if item.symbol_id in seen_symbols:
            issues.append(f"duplicate symbol_id {item.symbol_id}")
            continue
        seen_symbols.add(item.symbol_id)

        if not item.validation_benchmarks:
            issues.append(f"item {item.id} missing validation_benchmarks")
            continue
        for bench in item.validation_benchmarks:
            if bench.key not in baseline_keys:
                issues.append(f"item {item.id} benchmark key {bench.key!r} not in baseline")

        meta = graph.symbols.get(item.symbol_id)
        requires_human = item.requires_human_approval
        if meta and meta.security_risk >= RISK_HUMAN_THRESHOLD:
            requires_human = True
            warnings.append(f"item {item.id} flagged requires_human_approval (security risk)")

        cleaned.append(item.model_copy(update={"requires_human_approval": requires_human}))

    budget = sum(i.budget_weight for i in cleaned)
    if budget > config.global_budget:
        issues.append(f"budget_weight sum {budget} exceeds global_budget {config.global_budget}")

    if issues:
        raise PlanValidationError(issues)
    return cleaned, warnings


def build_hotspot_plan(
    items: list[HotspotPlanItem],
    baseline: BaselineReport,
    graph: CodeMapGraph,
    config: OptimizationStageConfig,
    *,
    stop_reason: StopReason = "complete",
) -> HotspotPlan:
    items = attach_default_benchmarks(items, baseline)
    validated, _warnings = validate_plan_items(items, baseline, graph, config)
    for i, item in enumerate(validated, start=1):
        validated[i - 1] = item.model_copy(update={"rank": i})
    return HotspotPlan(global_budget=config.global_budget, items=validated, stop_reason=stop_reason)