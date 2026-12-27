"""O1-B Hotspot Analyst: LLM hypotheses with template fallback."""

from __future__ import annotations

import json
from typing import Any, Callable

from optimization.models import ApproachTag, HotspotPlanItem, HotspotPlan
from optimization.plan_validate import build_hotspot_plan
from optimization.models import BaselineReport, CodeMapGraph
from optimization.stage_config import OptimizationStageConfig

LLMCallback = Callable[[str, dict[str, Any]], dict[str, Any] | None]

_TEMPLATE_TAGS: list[ApproachTag] = [
    "algo_replace",
    "cache",
    "avoid_allocation",
    "lazy_eval",
]


def _template_hypothesis(item: HotspotPlanItem) -> tuple[str, list[ApproachTag]]:
    ev = item.profiler_evidence[0] if item.profiler_evidence else None
    pct = ev.mean_inclusive_pct if ev else 0.0
    cv = ev.cv if ev else 0.0
    tags = list(_TEMPLATE_TAGS[:2])
    hypothesis = (
        f"Symbol {item.symbol_id} shows ~{pct:.1f}% inclusive CPU (CV={cv:.2f}); "
        f"apply {tags[0]} then {tags[1]} while preserving API behavior."
    )
    return hypothesis, tags


def enrich_item(
    item: HotspotPlanItem,
    *,
    llm_callback: LLMCallback | None = None,
    llm_context: dict[str, Any] | None = None,
) -> HotspotPlanItem:
    if llm_callback is None:
        if item.hypothesis:
            return item.model_copy(update={"constraints": ["preserve_public_api"]})
        hypothesis, tags = _template_hypothesis(item)
        return item.model_copy(
            update={"hypothesis": hypothesis, "proposed_approaches": tags, "constraints": ["preserve_public_api"]}
        )

    payload = {
        "item": item.model_dump(mode="json"),
        "context": llm_context or {},
    }
    prompt = json.dumps({"task": "hotspot_hypothesis", "payload": payload})
    raw = llm_callback(prompt, payload)
    if raw is None:
        hypothesis, tags = _template_hypothesis(item)
        return item.model_copy(
            update={"hypothesis": hypothesis, "proposed_approaches": tags, "constraints": ["preserve_public_api"]}
        )
    try:
        parsed = HotspotPlanItem.model_validate({**item.model_dump(), **raw})
        if not parsed.hypothesis:
            raise ValueError("empty hypothesis")
        return parsed
    except Exception:
        hypothesis, tags = _template_hypothesis(item)
        return item.model_copy(
            update={"hypothesis": hypothesis, "proposed_approaches": tags, "constraints": ["preserve_public_api"]}
        )


def run_hotspot_analyst(
    draft_items: list[HotspotPlanItem],
    baseline: BaselineReport,
    graph: CodeMapGraph,
    config: OptimizationStageConfig,
    *,
    llm_callback: LLMCallback | None = None,
    llm_context: dict[str, Any] | None = None,
) -> HotspotPlan:
    enriched = [
        enrich_item(item, llm_callback=llm_callback, llm_context=llm_context) for item in draft_items
    ]
    if not enriched:
        return HotspotPlan(global_budget=config.global_budget, items=[], stop_reason="no_eligible_hotspots")
    return build_hotspot_plan(enriched, baseline, graph, config)
