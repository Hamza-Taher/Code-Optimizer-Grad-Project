"""scoring.py - Phase 2: skip rules and the weighted risk score."""
from __future__ import annotations

import posixpath

from pydantic import BaseModel

from .models import FunctionInfo, ScoredFunction, ScoredResult, SignalsResult


class ScoringConfig(BaseModel):
    """All tunable numbers in one place. The weights are placeholders to agree on with the team."""
    w_uncovered: float = 0.35
    w_complexity: float = 0.25
    w_fan_in: float = 0.15
    w_sensitivity: float = 0.25
    min_body_lines: int = 3          # functions shorter than this are skipped as trivial
    min_risk_score: float = 0.0      # scored functions below this are skipped too


def _is_test_file(path: str) -> bool:
    name = posixpath.basename(path)
    folders = path.split("/")[:-1]
    if name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py")):
        return True
    return "tests" in folders or "test" in folders


def skip_reason(fn: FunctionInfo, cfg: ScoringConfig) -> str | None:
    """Return why this function should not get new tests, or None to keep it."""
    if _is_test_file(fn.file):
        return "test_file"
    short = fn.target.split("::")[-1].split(".")[-1]
    if short.startswith("__") and short.endswith("__") and fn.signals.complexity == 0.0:
        return "dunder_without_logic"
    if len(fn.source.strip().splitlines()) < cfg.min_body_lines:
        return "trivial"
    if fn.signals.uncovered == 0.0:
        return "fully_covered"
    return None


def risk_score(fn: FunctionInfo, cfg: ScoringConfig) -> float:
    s = fn.signals
    score = (cfg.w_uncovered * s.uncovered + cfg.w_complexity * s.complexity
             + cfg.w_fan_in * s.fan_in + cfg.w_sensitivity * s.sensitivity)
    return round(min(score, 1.0), 4)


def risk_reasons(fn: FunctionInfo) -> list[str]:
    s = fn.signals
    reasons: list[str] = []
    if s.uncovered > 0:
        reasons.append(f"{round(s.uncovered * 100)}% of statements uncovered")
    if s.sensitivity >= 0.6:
        reasons.append("calls sensitive APIs (eval/exec/subprocess/network/delete)")
    elif s.sensitivity > 0:
        reasons.append("touches files, input or network")
    if s.complexity >= 0.5:
        reasons.append("high branching complexity")
    if s.fan_in >= 0.4:
        reasons.append("called from many places")
    if s.changed:
        reasons.append("changed in this stage")
    if s.impacted:
        reasons.append("calls changed code")
    return reasons


def score_signals(signals: SignalsResult, cfg: ScoringConfig | None = None) -> ScoredResult:
    cfg = cfg or ScoringConfig()
    kept: list[ScoredFunction] = []
    skipped: list[str] = []
    counts: dict[str, int] = {}

    for fn in signals.functions:
        reason = skip_reason(fn, cfg)
        if reason is None:
            score = risk_score(fn, cfg)
            if score < cfg.min_risk_score:
                reason = "below_min_risk"
        if reason is not None:
            skipped.append(f"{fn.target} ({reason})")
            counts[reason] = counts.get(reason, 0) + 1
            continue
        kept.append(ScoredFunction(**fn.model_dump(), risk_score=score, risk_reasons=risk_reasons(fn)))

    kept.sort(key=lambda f: f.risk_score, reverse=True)
    warnings = list(signals.warnings)
    if not kept:
        warnings.append("No functions left to test after skipping.")
    return ScoredResult(
        root=signals.root,
        fingerprint=signals.fingerprint,
        functions=kept,
        skipped=skipped,
        skipped_counts=counts,
        warnings=warnings,
    )