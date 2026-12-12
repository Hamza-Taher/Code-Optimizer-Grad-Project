"""O2-C candidate batch: filter, dedupe, assemble."""

from __future__ import annotations

from optimization.models import CandidateBatch, HotspotPlanItem, PatchCandidate


def dedupe_candidates(candidates: list[PatchCandidate]) -> list[PatchCandidate]:
    seen: set[str] = set()
    out: list[PatchCandidate] = []
    for c in candidates:
        key = c.diff_hash or c.diff
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def build_candidate_batch(
    item: HotspotPlanItem,
    candidates: list[PatchCandidate],
    *,
    generation_stats: dict | None = None,
) -> CandidateBatch:
    static_ok = [c for c in candidates if c.static_gates.passed]
    built = [c for c in static_ok if c.build_ok and c.smoke_tests_ok]
    deduped = dedupe_candidates(built or static_ok or candidates)

    stats = dict(generation_stats or {})
    stats.update(
        {
            "requested": len(candidates),
            "static_pass": len(static_ok),
            "smoke_pass": len(built),
            "deduped": len(deduped),
        }
    )

    if not deduped:
        return CandidateBatch(
            hotspot_id=item.id,
            candidates=[],
            generation_stats=stats,
            empty_batch_reason="no_candidates_after_smoke",
        )
    return CandidateBatch(
        hotspot_id=item.id,
        candidates=deduped,
        generation_stats=stats,
    )