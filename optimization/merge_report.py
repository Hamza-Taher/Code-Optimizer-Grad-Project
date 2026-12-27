"""Merge stage artifacts into OptimizationReport + llm_view slice."""

from __future__ import annotations

from typing import Any

from optimization.models import (
    CriticVerdict,
    HotspotOutcome,
    HotspotPlan,
    OptimizationPreflight,
    OptimizationReport,
)


def to_llm_view(report: OptimizationReport) -> dict[str, Any]:
    """Redacted view safe for LLM prompts (no diffs, no raw paths)."""
    plan_slice = None
    if report.plan:
        plan_slice = {
            "schema_version": report.plan.schema_version,
            "global_budget": report.plan.global_budget,
            "stop_reason": report.plan.stop_reason,
            "items": [
                {
                    "id": it.id,
                    "rank": it.rank,
                    "symbol_id": it.symbol_id,
                    "deterministic_score": round(it.deterministic_score, 4),
                    "proposed_approaches": it.proposed_approaches,
                    "validation_benchmarks": [b.key for b in it.validation_benchmarks],
                    "requires_human_approval": it.requires_human_approval,
                }
                for it in report.plan.items
            ],
        }

    outcomes = []
    for outcome in report.hotspot_outcomes:
        v = outcome.verdict
        if v is None:
            outcomes.append({"hotspot_id": outcome.hotspot_id, "accepted": outcome.accepted})
            continue
        outcomes.append(
            {
                "hotspot_id": outcome.hotspot_id,
                "accepted": outcome.accepted,
                "gate3_passed": v.gate3_passed,
                "winner_candidate_id": v.winner_candidate_id,
                "speedup_median": v.speedup_median,
                "ci_low": v.ci_low,
                "ci_high": v.ci_high,
                "evidence": [e.model_dump() for e in v.evidence],
                "reject_reasons": [{"code": r.code, "message": r.message} for r in v.reject_reasons],
            }
        )

    return {
        "schema_version": report.schema_version,
        "gate2_passed": report.gate2_passed,
        "gate3_summary": report.gate3_summary,
        "plan": plan_slice,
        "hotspot_outcomes": outcomes,
        "stage_stats": report.stage_stats,
        "preflight_ready": report.preflight.ready if report.preflight else False,
    }


def merge_optimization_report(
    *,
    preflight: OptimizationPreflight,
    plan: HotspotPlan | None,
    verdicts: list[CriticVerdict] | None = None,
    stage_stats: dict[str, Any] | None = None,
) -> OptimizationReport:
    verdicts = verdicts or []
    outcomes: list[HotspotOutcome] = []
    gate3_summary: dict[str, bool] = {}
    for v in verdicts:
        gate3_summary[v.hotspot_id] = v.gate3_passed
        outcomes.append(
            HotspotOutcome(hotspot_id=v.hotspot_id, accepted=bool(v.winner_candidate_id), verdict=v)
        )
    return OptimizationReport(
        gate2_passed=preflight.gate2_passed,
        gate3_summary=gate3_summary,
        hotspot_outcomes=outcomes,
        plan=plan,
        preflight=preflight,
        stage_stats=stage_stats or {},
    )


def to_markdown(report: OptimizationReport, patch: str) -> str:
    """Summary for a person: what changed, how it was checked, and what to look at."""
    stats = report.stage_stats
    out = ["# Optimization summary", ""]
    if stats.get("mode") == "plan_only":
        out += ["Hotspots were ranked, nothing was changed.", ""]
        out += [f"{it.rank}. `{it.symbol_id.removeprefix('sym_')}`: {it.hypothesis}"
                for it in (report.plan.items if report.plan else [])]
        return "\n".join(out) + "\n"

    changes = stats.get("changes", [])
    out.append(f"{len(changes)} of {stats['hotspots_processed']} hotspots improved. "
               f"All {stats['tests_passing']} tests that passed before still pass."
               if changes else f"No change was kept ({stats['hotspots_processed']} hotspots tried).")
    out.append("")
    if changes:
        what = "the tests that use the function most" if stats.get("language", "python") == "python" else \
            "the time spent in the function during the test run"
        out += [f"Speedup is for {what}, with a 95% interval.", "",
                "| Function | Speedup | Change |", "|---|---|---|"]
        for c in changes:
            out.append(f"| `{c['file']}`: `{c['function']}` | {c['speedup']:.2f}x "
                       f"({c['ci_low']:.2f} to {c['ci_high']:.2f}) | {c['rationale']} |")
        if total := stats.get("all_tests_s"):
            out += ["", f"Time inside all tests: {total['before']:.3f} s before, {total['after']:.3f} s after."]
        assumptions = list(dict.fromkeys(a for c in changes for a in c["assumptions"]))
        if assumptions:
            out += ["", "## Check before merging", "",
                    "The tests agree with these, but they cannot be proven from the code:", ""]
            out += [f"- {a}" for a in assumptions]
    if stats.get("needs_approval"):
        out += ["", "## Skipped: security-related", "", "Use `--skip-human-approval` to include them.", ""]
        out += [f"- `{s.removeprefix('sym_')}`" for s in stats["needs_approval"]]
    if stats.get("warnings"):
        out += ["", "## Warnings", ""] + [f"- {w}" for w in stats["warnings"]]
    if stats.get("hot_without_candidates"):
        out += ["", "## Slow functions without an automatic fix", ""]
        out += [f"- `{s.removeprefix('sym_')}`" for s in stats["hot_without_candidates"][:15]]
    if patch:
        out += ["", "## Patch", "", "```diff", patch.rstrip().replace("\r\n", "\n"), "```"]
    return "\n".join(out) + "\n"
