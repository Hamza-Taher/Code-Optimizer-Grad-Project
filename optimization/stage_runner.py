"""Full Stage 3 orchestration: O0 → O1 → O2 → O3 per hotspot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from optimization.baseline_builder import capture_baseline_timings
from optimization.code_intelligence import build_code_map, write_code_map
from optimization.critic_correctness import run_correctness_batch
from optimization.gateway.router import ModelRouter
from optimization.hotspot_analyst import run_hotspot_analyst
from optimization.hotspot_scoring import draft_plan_items
from optimization.merge_report import merge_optimization_report, to_llm_view
from optimization.models import CriticVerdict, OptimizationReport
from optimization.optimizer import generate_candidates
from optimization.optimizer_batch import build_candidate_batch
from optimization.optimizer_sandbox import evaluate_candidate
from optimization.performance_critic import run_performance_critic
from optimization.preflight import load_stage_context, read_profile_json, run_preflight, write_preflight_json
from optimization.profiler_capture import ensure_profiler_bundles
from optimization.recipes import load_stage_recipes
from optimization.sandbox.adapters.registry import get_adapter
from optimization.stage_config import OptimizationStageConfig as Config


def _sandbox_benchmark_runner(
    repo_path: Path,
    recipes: Any,
    config: Config,
):
    def runner(item, batch, baseline, cfg):
        primary = recipes.primary()
        adapter = get_adapter(primary.ecosystem)
        cwd = repo_path / recipes.sub_project_path if recipes.sub_project_path else repo_path
        out: dict[str, dict[str, list[float]]] = {}
        keys = [b.key for b in item.validation_benchmarks] or [t.key for t in baseline.timings]
        from optimization.patch_apply import apply_file_content, apply_unified_diff
        from optimization.workspace import OptimizationWorkspace

        for cand in batch.candidates:
            if not cand.smoke_tests_ok:
                continue
            cand_map: dict[str, list[float]] = {}
            with OptimizationWorkspace(repo_path) as ws:
                if cand.file_patches:
                    for rel, content in cand.file_patches.items():
                        apply_file_content(ws.root, rel, content)
                elif cand.diff:
                    apply_unified_diff(ws.root, cand.diff)
                workspace = ws.cwd(recipes.sub_project_path)
                adapter.run_install(primary, workspace)
                for key in keys:
                    cand_map[key] = adapter.measure_benchmark_samples(
                        primary,
                        workspace,
                        key,
                        iterations=cfg.benchmark_iterations,
                        warmup=cfg.benchmark_warmup,
                    )
            out[cand.id] = cand_map
        return out

    return runner


def run_optimization_stage(
    artifacts_dir: Path,
    *,
    repo_path: Path | None = None,
    output_dir: Path | None = None,
    config: Config | None = None,
    plan_only: bool = False,
    strict: bool = False,
    skip_human_approval: bool = False,
    router: ModelRouter | None = None,
) -> tuple[int, OptimizationReport]:
    config = config or Config()
    artifacts_dir = artifacts_dir.resolve()
    output_dir = (output_dir or artifacts_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    preflight = run_preflight(artifacts_dir, config=config, strict=strict)
    write_preflight_json(preflight, output_dir / "optimization_preflight.json")
    if not preflight.ready:
        report = merge_optimization_report(preflight=preflight, plan=None)
        return 1, report

    testing, baseline, code_map, bundles = load_stage_context(artifacts_dir)
    profile = read_profile_json(artifacts_dir)
    recipes = load_stage_recipes(profile)

    if repo_path is not None:
        repo_path = repo_path.resolve()
        if not code_map.symbols:
            code_map = write_code_map(repo_path, artifacts_dir / "code_map.json")
        bundles = ensure_profiler_bundles(
            artifacts_dir,
            repo_path,
            recipes,
            config,
            capture_if_missing=True,
        )

    draft = draft_plan_items(bundles, code_map, baseline, config)
    llm_cb = router.complete_json if router and router.available else None
    plan = run_hotspot_analyst(draft, baseline, code_map, config, llm_callback=llm_cb)
    (output_dir / "hotspot_plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    if repo_path and not baseline.timings:
        baseline = capture_baseline_timings(repo_path, recipes, plan.items, config)
        (artifacts_dir / "baseline_report.json").write_text(baseline.model_dump_json(indent=2), encoding="utf-8")

    verdicts: list[CriticVerdict] = []
    stage_stats: dict[str, Any] = {"hotspots_processed": 0, "accepted": 0}

    if plan_only or not repo_path:
        report = merge_optimization_report(
            preflight=preflight,
            plan=plan,
            verdicts=[],
            stage_stats={**stage_stats, "mode": "plan_only"},
        )
        return 0, report

    eco = recipes.primary().ecosystem
    budget_used = 0.0

    for item in plan.items:
        if item.requires_human_approval and not skip_human_approval:
            continue
        if budget_used + item.budget_weight > config.global_budget:
            plan = plan.model_copy(update={"stop_reason": "budget_exhausted"})
            break

        llm_patch = None
        if router and router.available:
            llm_patch = lambda it, strat, ctx: None  # hook for future patch LLM
        raw_candidates = generate_candidates(
            item,
            repo_path,
            code_map,
            eco,
            config,
            llm_callback=llm_patch,
        )
        evaluated = [evaluate_candidate(c, repo_path, recipes) for c in raw_candidates]
        batch = build_candidate_batch(item, evaluated)

        (output_dir / f"candidate_batch_{item.id}.json").write_text(
            batch.model_dump_json(indent=2),
            encoding="utf-8",
        )

        if not batch.candidates:
            verdicts.append(
                CriticVerdict(
                    hotspot_id=item.id,
                    gate3_passed=False,
                    reject_reasons=[],
                    supervisor_summary="empty candidate batch",
                )
            )
            continue

        correctness = run_correctness_batch(item, batch, repo_path, recipes, testing)
        for cand in batch.candidates:
            t_ok, e_ok = correctness.get(cand.id, (False, False))
            cand.tests_passed = t_ok
            cand.equivalence_ok = e_ok

        def correctness_checker(_it, bat):
            return {c.id: correctness.get(c.id, (c.tests_passed or False, c.equivalence_ok or False)) for c in bat.candidates}

        verdict = run_performance_critic(
            item,
            batch,
            baseline,
            config,
            correctness_checker=correctness_checker,
            benchmark_runner=_sandbox_benchmark_runner(repo_path, recipes, config),
        )
        verdicts.append(verdict)
        (output_dir / f"critic_verdict_{item.id}.json").write_text(
            verdict.model_dump_json(indent=2),
            encoding="utf-8",
        )
        stage_stats["hotspots_processed"] += 1
        if verdict.winner_candidate_id:
            stage_stats["accepted"] += 1
        budget_used += item.budget_weight

    report = merge_optimization_report(
        preflight=preflight,
        plan=plan,
        verdicts=verdicts,
        stage_stats=stage_stats,
    )
    (output_dir / "optimization_report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    (output_dir / "optimization_llm_view.json").write_text(
        json.dumps(to_llm_view(report), indent=2),
        encoding="utf-8",
    )
    return 0, report