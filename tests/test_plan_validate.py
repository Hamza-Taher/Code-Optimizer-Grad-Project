import pytest

from optimization.models import (
    BaselineReport,
    BaselineTiming,
    BenchmarkKey,
    CodeMapGraph,
    CodeMapSymbol,
    HotspotPlanItem,
)
from optimization.plan_validate import PlanValidationError, build_hotspot_plan, validate_plan_items
from optimization.stage_config import OptimizationStageConfig


def _baseline() -> BaselineReport:
    return BaselineReport(timings=[BaselineTiming(key="sym_a", median_wall_s=1.0, share=0.1)])


def _graph() -> CodeMapGraph:
    return CodeMapGraph(
        symbols={
            "sym_a": CodeMapSymbol(symbol_id="sym_a", file_id="f1"),
            "sym_b": CodeMapSymbol(symbol_id="sym_b", file_id="f2", security_risk=0.9),
        }
    )


def test_validate_rejects_unknown_benchmark_key():
    items = [
        HotspotPlanItem(
            id="h1",
            symbol_id="sym_a",
            validation_benchmarks=[BenchmarkKey(key="missing")],
        )
    ]
    with pytest.raises(PlanValidationError):
        validate_plan_items(items, _baseline(), _graph(), OptimizationStageConfig())


def test_validate_budget_cap():
    items = [
        HotspotPlanItem(
            id="h1",
            symbol_id="sym_a",
            validation_benchmarks=[BenchmarkKey(key="sym_a")],
            budget_weight=11,
        )
    ]
    with pytest.raises(PlanValidationError):
        validate_plan_items(items, _baseline(), _graph(), OptimizationStageConfig(global_budget=10))


def test_build_hotspot_plan_flags_high_security_risk():
    items = [
        HotspotPlanItem(
            id="h1",
            symbol_id="sym_b",
            validation_benchmarks=[BenchmarkKey(key="sym_a")],
        )
    ]
    plan = build_hotspot_plan(items, _baseline(), _graph(), OptimizationStageConfig())
    assert plan.items[0].requires_human_approval