from optimization.hotspot_scoring import (
    bfs_impact_closure,
    draft_plan_items,
    fuse_profiler_bundles,
    weighted_score,
)
from optimization.models import (
    BaselineReport,
    BaselineTiming,
    CodeMapGraph,
    CodeMapSymbol,
    ProfilerBundle,
    ProfilerSymbolRow,
    StableHotspotCandidate,
)
from optimization.stage_config import OptimizationStageConfig


def _graph() -> CodeMapGraph:
    return CodeMapGraph(
        symbols={
            "sym_hot": CodeMapSymbol(
                symbol_id="sym_hot",
                file_id="f1",
                fan_in=5,
                cyclomatic_complexity=8,
                uncovered_branch_density=0.4,
            ),
            "sym_neighbor": CodeMapSymbol(symbol_id="sym_neighbor", file_id="f2", fan_in=2),
            "sym_unstable": CodeMapSymbol(symbol_id="sym_unstable", file_id="f3"),
            "sym_excluded": CodeMapSymbol(symbol_id="sym_excluded", file_id="f4", excluded=True),
        },
        edges=[("sym_hot", "sym_neighbor")],
    )


def _bundles() -> list[ProfilerBundle]:
    stable_rows = [
        ProfilerSymbolRow(symbol_id="sym_hot", file_id="f1", inclusive_pct=40.0, sample_count=100),
        ProfilerSymbolRow(symbol_id="sym_unstable", file_id="f3", inclusive_pct=30.0, sample_count=50),
    ]
    return [
        ProfilerBundle(run_id="r1", symbols=stable_rows),
        ProfilerBundle(
            run_id="r2",
            symbols=[
                ProfilerSymbolRow(symbol_id="sym_hot", file_id="f1", inclusive_pct=42.0, sample_count=110),
                ProfilerSymbolRow(symbol_id="sym_unstable", file_id="f3", inclusive_pct=10.0, sample_count=40),
            ],
        ),
    ]


def test_fuse_drops_high_cv_symbol():
    config = OptimizationStageConfig()
    fused = fuse_profiler_bundles(_bundles(), config)
    assert "sym_hot" in fused
    assert "sym_unstable" not in fused


def test_bfs_closure_includes_neighbor():
    graph = _graph()
    closure = bfs_impact_closure(["sym_hot"], graph, max_hops=1)
    assert closure == {"sym_hot", "sym_neighbor"}


def test_draft_plan_items_ranks_hot_symbol_first():
    baseline = BaselineReport(
        timings=[
            BaselineTiming(key="sym_hot", median_wall_s=0.5, share=0.2),
            BaselineTiming(key="sym_neighbor", median_wall_s=0.1, share=0.05),
        ]
    )
    items = draft_plan_items(_bundles(), _graph(), baseline, OptimizationStageConfig(top_k=5))
    assert items
    assert items[0].symbol_id == "sym_hot"
    assert items[0].rank == 1


def test_weighted_score_prefers_high_profiler_signal():
    graph = _graph()
    config = OptimizationStageConfig()
    hot = StableHotspotCandidate(
        symbol_id="sym_hot", file_id="f1", mean_inclusive_pct=40, cv=0.05, sample_count=100
    )
    cold = StableHotspotCandidate(
        symbol_id="sym_neighbor", file_id="f2", mean_inclusive_pct=2, cv=0.05, sample_count=10
    )
    assert weighted_score("sym_hot", hot, graph, config) > weighted_score(
        "sym_neighbor", cold, graph, config
    )