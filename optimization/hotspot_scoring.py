"""O1-A deterministic hotspot scoring: profiler fusion, BFS closure, weighted top-K."""

from __future__ import annotations

import heapq
import math
import statistics
import uuid
from collections import defaultdict, deque
from typing import Iterable

from optimization.models import (
    BaselineReport,
    CodeMapGraph,
    HotspotPlanItem,
    ProfilerBundle,
    ProfilerEvidence,
    StableHotspotCandidate,
)
from optimization.stage_config import OptimizationStageConfig


def fuse_profiler_bundles(
    bundles: list[ProfilerBundle],
    config: OptimizationStageConfig,
) -> dict[str, StableHotspotCandidate]:
    """Aggregate inclusive CPU per symbol across runs; drop unstable symbols."""
    if len(bundles) < config.min_profiler_runs:
        return {}

    per_symbol: dict[str, list[tuple[str, float, int, str]]] = defaultdict(list)
    for bundle in bundles:
        for row in bundle.symbols:
            per_symbol[row.symbol_id].append(
                (bundle.run_id, row.inclusive_pct, row.sample_count, row.file_id)
            )

    stable: dict[str, StableHotspotCandidate] = {}
    for symbol_id, rows in per_symbol.items():
        pcts = [r[1] for r in rows]
        mean_pct = statistics.fmean(pcts)
        if mean_pct <= 0:
            continue
        stdev = statistics.pstdev(pcts) if len(pcts) > 1 else 0.0
        cv = stdev / mean_pct
        if cv > config.max_profiler_cv:
            continue
        sample_count = sum(r[2] for r in rows)
        run_ids = [r[0] for r in rows]
        file_id = rows[0][3]
        evidence = ProfilerEvidence(
            run_ids=run_ids,
            mean_inclusive_pct=mean_pct,
            cv=cv,
            sample_count=sample_count,
            stable=True,
        )
        stable[symbol_id] = StableHotspotCandidate(
            symbol_id=symbol_id,
            file_id=file_id,
            mean_inclusive_pct=mean_pct,
            cv=cv,
            sample_count=sample_count,
            profiler_evidence=evidence,
        )
    return stable


def build_adjacency(graph: CodeMapGraph) -> dict[str, set[str]]:
    """Undirected adjacency for impact closure (callers + callees)."""
    adj: dict[str, set[str]] = defaultdict(set)
    for a, b in graph.edges:
        adj[a].add(b)
        adj[b].add(a)
    return adj


def bfs_impact_closure(
    seed_symbol_ids: Iterable[str],
    graph: CodeMapGraph,
    *,
    max_hops: int = 2,
) -> set[str]:
    """Expand seed symbols along the dependency graph up to max_hops."""
    adj = build_adjacency(graph)
    seen: set[str] = set(seed_symbol_ids)
    queue: deque[tuple[str, int]] = deque((s, 0) for s in seed_symbol_ids)
    while queue:
        node, depth = queue.popleft()
        if depth >= max_hops:
            continue
        for nbr in adj.get(node, ()):
            if nbr in seen:
                continue
            seen.add(nbr)
            queue.append((nbr, depth + 1))
    return seen


def _baseline_share(symbol_id: str, baseline: BaselineReport) -> float:
    for t in baseline.timings:
        if t.key == symbol_id:
            return t.share
    return 0.0


def is_eligible(
    symbol_id: str,
    candidate: StableHotspotCandidate,
    graph: CodeMapGraph,
    baseline: BaselineReport,
    config: OptimizationStageConfig,
) -> bool:
    meta = graph.symbols.get(symbol_id)
    if meta is None:
        return False
    if meta.excluded or meta.skipped_path or meta.generated or meta.syntax_error:
        return False
    share = _baseline_share(symbol_id, baseline)
    if candidate.mean_inclusive_pct < config.min_inclusive_pct and share < config.min_baseline_timing_share:
        return False
    return True


def weighted_score(
    symbol_id: str,
    candidate: StableHotspotCandidate,
    graph: CodeMapGraph,
    config: OptimizationStageConfig,
) -> float:
    w = config.weights()
    meta = graph.symbols.get(symbol_id)
    if meta is None:
        return 0.0

    prof = min(candidate.mean_inclusive_pct / 100.0, 1.0)
    graph_term = min(math.log1p(max(meta.fan_in, 0)) / math.log1p(50), 1.0)
    cov = min(max(meta.uncovered_branch_density, 0.0), 1.0)
    cpx = min(meta.cyclomatic_complexity / 20.0, 1.0)
    io_bonus = 1.0 if meta.io_boundary else 0.0
    risk_pen = min(max(meta.security_risk, 0.0), 1.0)
    test_pen = 1.0 - min(max(meta.test_proximity, 0.0), 1.0)

    return (
        w["prof"] * prof
        + w["graph"] * graph_term
        + w["cov"] * cov
        + w["cpx"] * cpx
        + w["io"] * io_bonus
        - w["risk"] * risk_pen
        - w["test"] * test_pen
    )


def top_k_candidates(
    scored: list[tuple[str, float, StableHotspotCandidate]],
    k: int,
) -> list[tuple[str, float, StableHotspotCandidate]]:
    """Return top-K by score (descending)."""
    return heapq.nlargest(k, scored, key=lambda row: row[1])


def draft_plan_items(
    bundles: list[ProfilerBundle],
    graph: CodeMapGraph,
    baseline: BaselineReport,
    config: OptimizationStageConfig | None = None,
    *,
    limit: int | None = None,
) -> list[HotspotPlanItem]:
    """Full O1-A pipeline: fuse → closure → score → top-K draft items."""
    config = config or OptimizationStageConfig()
    fused = fuse_profiler_bundles(bundles, config)
    if not fused:
        return []

    seeds = sorted(
        fused.keys(),
        key=lambda s: fused[s].mean_inclusive_pct,
        reverse=True,
    )[: max(limit or config.top_k, 1)]
    closure = bfs_impact_closure(seeds, graph, max_hops=2)

    scored: list[tuple[str, float, StableHotspotCandidate]] = []
    for symbol_id in closure:
        cand = fused.get(symbol_id)
        if cand is None:
            # graph-only neighbor: synthesize low profiler stats
            meta = graph.symbols.get(symbol_id)
            if meta is None:
                continue
            cand = StableHotspotCandidate(
                symbol_id=symbol_id,
                file_id=meta.file_id,
                mean_inclusive_pct=0.0,
                cv=0.0,
                sample_count=0,
            )
        if not is_eligible(symbol_id, cand, graph, baseline, config):
            continue
        score = weighted_score(symbol_id, cand, graph, config)
        cand.deterministic_score = score
        scored.append((symbol_id, score, cand))

    top = top_k_candidates(scored, limit or config.top_k)
    items: list[HotspotPlanItem] = []
    for rank, (symbol_id, score, cand) in enumerate(top, start=1):
        evidence = cand.profiler_evidence
        items.append(
            HotspotPlanItem(
                id=f"hs_{uuid.uuid4().hex[:12]}",
                rank=rank,
                symbol_id=symbol_id,
                file_id=cand.file_id,
                deterministic_score=score,
                profiler_evidence=[evidence] if evidence else [],
            )
        )
    return items
