"""run_strategist.py - run all four Strategist phases and save every handover file.

    py run_strategist.py --root path\\to\\repo --coverage results\\coverage.json --out results
    py run_strategist.py --root . --no-llm        # skip Gemini, deterministic plan only

Writes signals.json, scored.json, plan_draft.json and test_plan.json to --out.
The Test Writer reads test_plan.json (each item already carries source, missing
lines/branches and callee signatures).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from test_strategist.budget import BudgetConfig, select_targets
from test_strategist.enrich import enrich_plan
from test_strategist.models import EnrichedItem, StrategyPlan
from test_strategist.phase1_signals import signals_for_project
from test_strategist.scoring import score_signals


def run(root, coverage=None, out="results", use_llm=True, llm=None, budget: BudgetConfig | None = None):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    signals = signals_for_project(root, coverage)
    (out / "signals.json").write_text(signals.model_dump_json(indent=2), encoding="utf-8")

    scored = score_signals(signals)
    (out / "scored.json").write_text(scored.model_dump_json(indent=2), encoding="utf-8")

    draft = select_targets(scored, budget)
    (out / "plan_draft.json").write_text(draft.model_dump_json(indent=2), encoding="utf-8")

    if use_llm:
        plan = enrich_plan(draft, scored, llm) if llm else enrich_plan(draft, scored)
    else:
        plan = StrategyPlan(root=draft.root, fingerprint=draft.fingerprint, warnings=list(draft.warnings),
                            items=[EnrichedItem(**i.model_dump()) for i in draft.items])
    (out / "test_plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    return plan


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--coverage", default=None)
    ap.add_argument("--out", default="results")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    plan = run(a.root, a.coverage, a.out, use_llm=not a.no_llm)
    print(f"{len(plan.items)} targets -> {Path(a.out) / 'test_plan.json'}")
    for w in plan.warnings:
        print("warning:", w)
