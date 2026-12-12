"""O2-A Optimizer: best-of-N candidate generation (transforms + optional LLM)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Callable

from optimization.ecosystems import Ecosystem
from optimization.models import (
    ApproachTag,
    CodeMapGraph,
    HotspotPlanItem,
    PatchCandidate,
    StaticGateResult,
)
from optimization.patch_apply import diff_hash, parse_touched_files, static_patch_gates
from optimization.stage_config import OptimizationStageConfig
from optimization.transforms.multilang import generate_marker_diff
from optimization.transforms.python_transforms import generate_python_diff

LLMPatchCallback = Callable[[HotspotPlanItem, ApproachTag, dict[str, Any]], str | None]

_STRATEGY_ORDER: list[ApproachTag] = [
    "algo_replace",
    "avoid_allocation",
    "cache",
    "lazy_eval",
    "data_structure",
]


def strategy_schedule(item: HotspotPlanItem, n: int) -> list[ApproachTag]:
    tags = list(item.proposed_approaches) or list(_STRATEGY_ORDER)
    out: list[ApproachTag] = []
    i = 0
    while len(out) < n:
        out.append(tags[i % len(tags)])
        i += 1
    return out


def _candidate_from_diff(
    item: HotspotPlanItem,
    strategy: ApproachTag,
    diff: str,
    rationale: str,
) -> PatchCandidate | None:
    passed, reasons = static_patch_gates(diff, allow_test_edits=False)
    gates = StaticGateResult(passed=passed, reasons=reasons)
    if not passed:
        return PatchCandidate(
            id=f"cand_{uuid.uuid4().hex[:10]}",
            strategy_tag=strategy,
            diff=diff,
            diff_hash=diff_hash(diff),
            static_gates=gates,
            rationale="; ".join(reasons),
        )
    touched = parse_touched_files(diff)
    return PatchCandidate(
        id=f"cand_{uuid.uuid4().hex[:10]}",
        strategy_tag=strategy,
        diff=diff,
        diff_hash=diff_hash(diff),
        files_touched=touched,
        static_gates=gates,
        rationale=rationale,
    )


def generate_candidates(
    item: HotspotPlanItem,
    repo_path: Path,
    graph: CodeMapGraph,
    ecosystem: Ecosystem,
    config: OptimizationStageConfig | None = None,
    *,
    llm_callback: LLMPatchCallback | None = None,
) -> list[PatchCandidate]:
    config = config or OptimizationStageConfig()
    n = min(config.default_n_candidates, item.max_optimizer_attempts)
    schedule = strategy_schedule(item, n)
    candidates: list[PatchCandidate] = []

    for strategy in schedule:
        diff: str | None = None
        if llm_callback is not None:
            diff = llm_callback(item, strategy, {"ecosystem": ecosystem})
        if diff is None and ecosystem == "python":
            result = generate_python_diff(repo_path, graph, item.symbol_id, strategy)
            if result is not None:
                _rel, diff = result
        elif diff is None and ecosystem in {"node", "java", "dotnet"}:
            result = generate_marker_diff(repo_path, graph, item.symbol_id, strategy)
            if result is not None:
                _rel, diff = result
        if not diff:
            continue
        cand = _candidate_from_diff(
            item,
            strategy,
            diff,
            rationale=f"{strategy} candidate for {item.symbol_id}",
        )
        if cand is not None:
            candidates.append(cand)

    return candidates


def generate_candidates_stub(
    item: HotspotPlanItem,
    config: OptimizationStageConfig | None = None,
) -> list[PatchCandidate]:
    """Backward-compatible stub signature used by early CLI paths."""
    _ = (item, config)
    return []