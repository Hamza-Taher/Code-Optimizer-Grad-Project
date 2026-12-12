"""O3-C winner selection and CriticVerdict assembly."""

from __future__ import annotations

from optimization.models import (
    CandidateBatch,
    CriticVerdict,
    EvidenceItem,
    Gate3CheckResult,
    HotspotPlanItem,
    PatchCandidate,
    RejectReason,
)
from optimization.critic_benchmarks import benchmark_iteration_stats


def pick_winner(
    survivors: list[PatchCandidate],
    gate3_by_candidate: dict[str, Gate3CheckResult],
    benchmark_stats: dict[str, list],
) -> CriticVerdict:
    """Choose max speedup among Gate3 passers; tie-break smaller diff."""
    passing = [
        c
        for c in survivors
        if gate3_by_candidate.get(c.id) and gate3_by_candidate[c.id].passed
    ]
    if not passing:
        return CriticVerdict(
            hotspot_id="",
            winner_candidate_id=None,
            gate3_passed=False,
            reject_reasons=[RejectReason(code="gate3_failed", message="No candidate met Gate 3")],
        )

    def sort_key(c: PatchCandidate) -> tuple[float, int]:
        g = gate3_by_candidate[c.id]
        return (g.speedup_median, -len(c.diff))

    winner = max(passing, key=sort_key)
    g = gate3_by_candidate[winner.id]
    stats = benchmark_stats.get(winner.id, [])
    return CriticVerdict(
        hotspot_id="",
        winner_candidate_id=winner.id,
        gate3_passed=True,
        speedup_median=g.speedup_median,
        ci_low=g.ci_low,
        ci_high=g.ci_high,
        equivalence_ok=True,
        tests_passed=True,
        evidence=[
            EvidenceItem(kind="benchmark_median", summary=f"speedup={g.speedup_median:.3f}"),
            EvidenceItem(kind="bootstrap_ci", summary=f"ci=[{g.ci_low:.3f}, {g.ci_high:.3f}]"),
        ],
        benchmark_stats=stats,
    )


def finalize_verdict(
    *,
    hotspot_item: HotspotPlanItem,
    batch: CandidateBatch,
    correctness: dict[str, tuple[bool, bool]],
    gate3_by_candidate: dict[str, Gate3CheckResult],
    benchmark_stats: dict[str, list],
) -> CriticVerdict:
    survivors: list[PatchCandidate] = []
    reject_reasons: list[RejectReason] = []

    for cand in batch.candidates:
        tests_ok, equiv_ok = correctness.get(cand.id, (False, False))
        if not tests_ok:
            reject_reasons.append(RejectReason(code="tests_failed", message=cand.id))
            continue
        if not equiv_ok:
            reject_reasons.append(RejectReason(code="equivalence_failed", message=cand.id))
            continue
        survivors.append(cand)

    if not survivors:
        return CriticVerdict(
            hotspot_id=hotspot_item.id,
            gate3_passed=False,
            reject_reasons=reject_reasons or [RejectReason(code="no_survivors", message="empty after O3-A")],
        )

    verdict = pick_winner(survivors, gate3_by_candidate, benchmark_stats)
    verdict.hotspot_id = hotspot_item.id
    verdict.reject_reasons.extend(reject_reasons)

    for cand in survivors:
        g = gate3_by_candidate.get(cand.id)
        if g and not g.passed:
            verdict.reject_reasons.append(
                RejectReason(code="gate3_failed", message=f"{cand.id}: ci_low={g.ci_low:.3f}")
            )
            for rv in g.regression_violations:
                verdict.regression_violations.append(rv)

    if verdict.winner_candidate_id:
        winner_g = gate3_by_candidate[verdict.winner_candidate_id]
        verdict.regression_violations = list(winner_g.regression_violations)
    return verdict