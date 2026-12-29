"""Stage 3 orchestration.

With a repository the stage is self-contained: it copies the project, installs it, measures
it, optimizes the copy and writes a patch. Artifacts of earlier stages are optional.
Without a repository it can only rank hotspots from artifacts that already exist.
"""

from __future__ import annotations

import json
import os
import shlex
import time
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from typing import Any, Callable

from optimization.code_intelligence import analyze_repo, split_symbol_id
from optimization.ecosystems import ecosystem_from_file
from optimization.foreign_project import PROJECTS, ForeignProject
from optimization.gateway.router import ModelRouter
from optimization.hotspot_analyst import run_hotspot_analyst
from optimization.hotspot_scoring import draft_plan_items
from optimization.measurement import (
    Baseline,
    best_share,
    check_tests,
    measure_baseline,
    profile_project,
    tests_for,
)
from optimization.merge_report import merge_optimization_report, to_llm_view, to_markdown
from optimization.models import (
    CandidateBatch,
    CriticVerdict,
    HotspotPlanItem,
    OptimizationPreflight,
    OptimizationReport,
    TestingReport,
    load_json_model,
)
from optimization.optimizer import generate_candidates
from optimization.patch_apply import make_diff
from optimization.performance_critic import run_performance_critic
from optimization.preflight import load_stage_context, read_profile_json, run_preflight, write_preflight_json
from optimization.python_project import PythonProject
from optimization.recipes import load_stage_recipes
from optimization.stage_config import OptimizationStageConfig as Config
from optimization.syntax import analyze_sources
from optimization.transforms.python_transforms import SMALL_GAINS
from optimization.workspace import SKIP_DIRS, ProjectError, Workspace

Log = Callable[[str], None]


def _write_json(path: Path, model: Any) -> None:
    path.write_text(model.model_dump_json(indent=2), encoding="utf-8")


def _blocked(output_dir: Path, reasons: list[str], **stats: Any) -> tuple[int, OptimizationReport]:
    preflight = OptimizationPreflight(ready=False, blocked_reasons=reasons)
    write_preflight_json(preflight, output_dir / "optimization_preflight.json")
    report = merge_optimization_report(preflight=preflight, plan=None, stage_stats=stats)
    _write_json(output_dir / "optimization_report.json", report)
    return 1, report


def _languages(folder: Path) -> list[str]:
    """Languages whose project files are in this folder, most likely first."""
    found = {ecosystem_from_file(p.name) for p in folder.iterdir()
             if p.is_file() and p.suffix not in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java", ".cs"}}
    return [x for x in ("python", "node", "java", "dotnet") if x in found]


def _find_project(repo: Path, subdir: str, language: str | None) -> tuple[str, str]:
    """(subfolder, language) of the project to optimize."""
    here = _languages(repo / subdir)
    if language in here or (language and subdir):
        return subdir, language
    if here and language is None:
        return subdir, here[0]
    found: list[tuple[str, str]] = []
    for folder, dirs, _names in os.walk(repo / subdir):
        rel = Path(folder).relative_to(repo).as_posix()
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        langs = [x for x in _languages(Path(folder)) if language in (None, x)]
        if langs:
            found.append((rel, langs[0]))
            dirs.clear()
        elif len(Path(folder).relative_to(repo / subdir).parts) >= 3:
            dirs.clear()
    if len({lang for _, lang in found}) == 1 and found[0][1] == "dotnet":
        return subdir, "dotnet"  # .NET test projects are found from the top folder
    if len(found) == 1:
        return found[0]
    if found:
        options = ", ".join(f"--subdir {rel} ({lang})" for rel, lang in found[:10])
        raise ProjectError(f"the repository holds several projects; choose one: {options}")
    raise ProjectError("no Python, JavaScript/TypeScript, Java or .NET project was found")


def _pytest_args(command: str) -> list[str] | None:
    """Arguments of a recorded `pytest ...` command; None if it is some other tool."""
    words = shlex.split(command)
    for prefix in (["pytest"], ["python", "-m", "pytest"], ["python3", "-m", "pytest"]):
        if words[: len(prefix)] == prefix:
            return words[len(prefix):]
    return None


def run_optimization_stage(
    artifacts_dir: Path | None = None,
    *,
    repo_path: Path | None = None,
    output_dir: Path | None = None,
    config: Config | None = None,
    plan_only: bool = False,
    strict: bool = False,
    skip_human_approval: bool = False,
    router: ModelRouter | None = None,
    subdir: str = "",
    python: str | None = None,
    language: str | None = None,
    test_args: list[str] | None = None,
    timeout: int = 900,
    apply: bool = False,
    log: Log = lambda _msg: None,
) -> tuple[int, OptimizationReport]:
    config = config or Config()
    if repo_path is None and artifacts_dir is None:
        raise ValueError("give a repository, an artifacts folder, or both")
    output_dir = (output_dir or artifacts_dir or Path("optimization_output")).resolve()
    if not output_dir.exists():
        output_dir.mkdir(parents=True)
        (output_dir / ".gitignore").write_text("*\n", encoding="utf-8")
    for pattern in ("candidate_batch_*.json", "critic_verdict_*.json", "optimized.patch", "optimization_summary.md"):
        for old in output_dir.glob(pattern):  # results of an earlier run would look current
            old.unlink()

    if repo_path is None:
        return _plan_from_artifacts(artifacts_dir.resolve(), output_dir, config, strict, router)

    repo_path = repo_path.resolve()
    if not repo_path.is_dir():
        return _blocked(output_dir, [f"not a folder: {repo_path}"])

    if artifacts_dir is not None:
        testing_file = artifacts_dir / "testing_report.json"
        if testing_file.is_file() and not load_json_model(TestingReport, testing_file).gate2_passed:
            return _blocked(output_dir, ["gate2_passed is false in testing_report.json"])
        if (artifacts_dir / "profile.json").is_file():
            recipes = load_stage_recipes(read_profile_json(artifacts_dir))
            subdir = subdir or recipes.sub_project_path
            commands = recipes.primary().test_commands
            if test_args is None and recipes.primary().ecosystem == "python" and commands:
                test_args = _pytest_args(commands[0])

    try:
        if not (repo_path / subdir).is_dir():
            raise ProjectError(f"no such folder in the repository: {subdir}")
        subdir, language = _find_project(repo_path, subdir, language)
        log(f"Project: {subdir or '.'} ({language})")
        if language != "python" and not find_spec("tree_sitter"):
            raise ProjectError("the code parsers are not installed: pip install -r requirements.txt")
        if language == "python":
            project: Workspace = PythonProject(
                repo_path, subdir=subdir, python=python, pytest_args=test_args, timeout=timeout, log=log)
        else:
            project = PROJECTS[language](repo_path, subdir=subdir, test_args=test_args, timeout=timeout, log=log)
        with project:
            return _optimize(
                project, output_dir, config, log=log, router=router, plan_only=plan_only,
                skip_human_approval=skip_human_approval, apply=apply)
    except ProjectError as e:
        return _blocked(output_dir, [str(e)])


def _optimize(
    project: Workspace,
    output_dir: Path,
    config: Config,
    *,
    log: Log,
    router: ModelRouter | None,
    plan_only: bool,
    skip_human_approval: bool,
    apply: bool,
) -> tuple[int, OptimizationReport]:
    project.prepare()
    log("Running the tests on the original code")
    baseline = measure_baseline(project, config)
    warnings = list(project.warnings)
    skipped = sum(o == "skipped" for o in baseline.not_passed.values())
    if skipped:
        warnings.append(f"{skipped} test(s) are skipped on this machine, so they check nothing")
    if len(baseline.not_passed) > skipped:
        warnings.append(f"{len(baseline.not_passed) - skipped} test(s) did not pass reliably on the original code "
                        "and are ignored")
    if baseline.collect_errors:
        names = ", ".join(e[0] or "conftest" for e in baseline.collect_errors[:5])
        warnings.append(f"{len(baseline.collect_errors)} test file(s) could not be loaded: {names}")
    log(f"  {len(baseline.passed)} passing tests, {baseline.suite_seconds:.1f} s per run")
    if getattr(project, "workers", 1) > 1:
        log(f"  the suite is slow, so it now runs in {project.workers} processes")

    if isinstance(project, ForeignProject) or baseline.suite_seconds > config.slow_suite_s:
        config = replace(config, min_profiler_runs=1)
    log("Profiling the project")
    if isinstance(project, PythonProject):
        graph, lines = analyze_repo(project.root)
    else:
        graph, lines = analyze_sources(project.root, project.ecosystem)
    profile_project(project, baseline, graph, lines, config)
    _write_json(output_dir / "code_map.json", graph)
    _write_json(output_dir / "baseline_report.json", baseline.report)
    bundle_dir = output_dir / "profiler_bundles"
    bundle_dir.mkdir(exist_ok=True)
    for bundle in baseline.bundles:
        _write_json(bundle_dir / f"{bundle.run_id}.json", bundle)

    preflight = OptimizationPreflight(
        ready=True, gate2_passed=True,
        profiler_bundle_paths=[str(bundle_dir / f"{b.run_id}.json") for b in baseline.bundles])
    write_preflight_json(preflight, output_dir / "optimization_preflight.json")

    llm = router.complete_json if router and router.available else None
    # Look at every hot function, then spend the budget on those with something to try.
    # Uneven profiles do not rule a function out: the benchmark decides whether a change helps.
    enough = config.min_seconds / max(baseline.profiled_seconds, 1e-9)
    lenient = replace(
        config, max_profiler_cv=float("inf"), min_inclusive_pct=min(config.min_inclusive_pct, 100 * enough),
        min_baseline_timing_share=min(config.min_baseline_timing_share, enough))
    hot = draft_plan_items(baseline.bundles, graph, baseline.report, lenient, limit=3000)
    chosen: list[tuple[bool, float, HotspotPlanItem]] = []
    too_small = 0
    nothing_to_try: list[str] = []
    for item in hot:
        if not tests_for(baseline, item.symbol_id, config):
            continue
        rel, _ = split_symbol_id(item.symbol_id)
        rules = generate_candidates(item, project.read(rel), config)
        if not rules and llm is None:
            nothing_to_try.append(item.symbol_id)
            continue
        # A cache also saves the time of the functions it calls; other rules change only its own work.
        with_callees = llm is not None or any(c.strategy_tag == "cache" for c in rules)
        small = all(note in SMALL_GAINS for c in rules for note in c.rationale.split("; ")) and bool(rules)
        needed = config.min_small_gain_share if small else config.min_test_share
        if best_share(baseline, item.symbol_id, with_callees=with_callees) < needed:
            too_small += 1
            continue
        usage = baseline.usage.get(item.symbol_id, {})
        chosen.append((not small, usage.get("cum" if with_callees else "own", 0.0), item.model_copy(update={
            "proposed_approaches": list(dict.fromkeys(c.strategy_tag for c in rules)),
            "hypothesis": rules[0].rationale if rules else "",
        })))
    # Rules that save only a fixed part of the time go last, so they cannot use up the time for the others.
    chosen.sort(key=lambda c: c[:2], reverse=True)
    items = [item for _, _, item in chosen[: min(config.top_k, int(config.global_budget))]]
    plan = run_hotspot_analyst(items, baseline.report, graph, config, llm_callback=llm)
    _write_json(output_dir / "hotspot_plan.json", plan)
    log(f"  {len(hot)} functions take enough time, {len(plan.items)} with something to try"
        + (f" ({too_small} more are too small a part of every test)" if too_small else ""))

    stats: dict[str, Any] = {
        "hotspots_processed": 0, "accepted": 0, "needs_approval": [], "warnings": warnings,
        "language": getattr(project, "ecosystem", "python"),
        "tests_passing": len(baseline.passed), "hot_without_candidates": nothing_to_try[:50],
        "too_small": too_small, "rejected": [], "not_tried": [],
        "where_time_goes": _where_time_goes(baseline, set(nothing_to_try), {i.symbol_id for i in plan.items}),
        "unmeasured_patterns": _unmeasured_patterns(project, graph, {i.symbol_id for i in hot}, config),
    }
    verdicts: list[CriticVerdict] = []
    accepted: list[dict[str, Any]] = []
    if plan_only:
        stats["mode"] = "plan_only"
    else:
        if isinstance(project, ForeignProject) and plan.items:
            log("Recording what the original functions return")
            project.record_originals([split_symbol_id(i.symbol_id) for i in plan.items], baseline.timeout)
        deadline = time.monotonic() + config.max_minutes * 60
        for item in plan.items:
            if time.monotonic() > deadline:
                stats["not_tried"].append(item.symbol_id)
                continue
            if item.requires_human_approval and not skip_human_approval:
                stats["needs_approval"].append(item.symbol_id)
                continue
            log(f"[{item.rank}/{len(plan.items)}] {item.symbol_id.removeprefix('sym_')}")
            verdict, change = _process(item, project, baseline, config, llm, output_dir)
            verdicts.append(verdict)
            stats["hotspots_processed"] += 1
            if change:
                accepted.append(change)
                log(f"  accepted: {verdict.speedup_median:.2f}x faster ({change['rationale']})")
            else:
                why = _why_rejected(verdict)
                stats["rejected"].append({"function": item.symbol_id, "tried": item.hypothesis, "why": why})
                log("  kept the original: " + why)
        if stats["not_tried"]:
            warnings.append(f"{len(stats['not_tried'])} function(s) were not tried, because the {config.max_minutes:.0f} "
                            "minutes for trying changes were over. Raise --max-minutes to try them")
        if accepted:
            log("Checking the final result with the whole test suite")
            _final_check(project, baseline, accepted, verdicts, stats)
        stats["accepted"] = len(accepted)
    stats["changes"] = [{k: v for k, v in c.items() if k not in {"old", "new"}} for c in accepted]

    originals: dict[str, str] = {}
    for change in accepted:
        originals.setdefault(change["file"], change["old"])
    finals = {rel: project.read(rel) for rel in originals}
    patch = "".join(make_diff(rel, originals[rel], finals[rel]) for rel in sorted(originals))
    if patch:
        (output_dir / "optimized.patch").write_bytes(patch.encode("utf-8"))
    if apply and accepted:
        stats["applied"] = _apply_to_repo(project.repo, originals, finals, warnings)

    report = merge_optimization_report(preflight=preflight, plan=plan, verdicts=verdicts, stage_stats=stats)
    _write_json(output_dir / "optimization_report.json", report)
    (output_dir / "optimization_llm_view.json").write_text(json.dumps(to_llm_view(report), indent=2), encoding="utf-8")
    (output_dir / "optimization_summary.md").write_text(to_markdown(report, patch), encoding="utf-8")
    return 0, report


def _where_time_goes(baseline: Baseline, no_rule: set[str], planned: set[str]) -> list[dict[str, Any]]:
    """The functions that do the most work themselves, not those that only call slow ones."""
    total = max(baseline.profiled_seconds, 1e-9)
    top = sorted(baseline.usage, key=lambda sid: baseline.usage[sid]["own"], reverse=True)[:15]
    return [{
        "function": sid, "share": round(100 * baseline.usage[sid]["own"] / total, 1),
        "calls": int(baseline.usage[sid]["calls"]),
        "state": "tried" if sid in planned else "no known slow pattern" if sid in no_rule else "not tried",
    } for sid in top if baseline.usage[sid]["own"] / total >= 0.005]


def _unmeasured_patterns(project: Workspace, graph: Any, hot: set[str], config: Config) -> list[dict[str, str]]:
    """Slow patterns in functions that the tests hardly use. Only a hint: nothing can be proven there."""
    found = []
    sources: dict[str, str] = {}
    for sid, symbol in graph.symbols.items():
        if sid in hot or symbol.excluded:
            continue
        rel, _ = split_symbol_id(sid)
        try:
            if rel not in sources:
                sources[rel] = project.read(rel)
            rules = generate_candidates(HotspotPlanItem(id="scan", symbol_id=sid), sources[rel], config)
        except (OSError, SyntaxError, ValueError, KeyError):
            continue
        # Other rules save a fixed part of the time, however much data there is.
        big = next((c for c in rules if c.strategy_tag == "data_structure" or "on every pass" in c.rationale
                    or "in one pass" in c.rationale or "huge power" in c.rationale), None)
        # `if type(x) in ...` in the patch means that x may be a set already. A benchmark finds that out, a hint cannot.
        if big and " if type(" not in big.diff:
            found.append({"function": sid, "pattern": big.rationale})
    return found


def _process(
    item: HotspotPlanItem, project: Workspace, baseline: Baseline, config: Config, llm: Any, output_dir: Path
) -> tuple[CriticVerdict, dict[str, Any] | None]:
    rel, qualname = split_symbol_id(item.symbol_id)
    old = project.read(rel)
    candidates = generate_candidates(item, old, config, llm_callback=llm)
    batch = CandidateBatch(
        hotspot_id=item.id, candidates=candidates, generation_stats={"generated": len(candidates)},
        empty_batch_reason=None if candidates else "no_candidates")
    tests = tests_for(baseline, item.symbol_id, config)
    if candidates:
        verdict = run_performance_critic(item, batch, project, baseline, tests, config)
    else:
        verdict = CriticVerdict(hotspot_id=item.id, supervisor_summary="no candidates")
    _write_json(output_dir / f"candidate_batch_{item.id}.json", batch)
    _write_json(output_dir / f"critic_verdict_{item.id}.json", verdict)
    winner = next((c for c in candidates if c.id == verdict.winner_candidate_id), None)
    if winner is None:
        return verdict, None
    return verdict, {
        "hotspot_id": item.id, "file": rel, "function": qualname, "old": old, "new": winner.file_patches[rel],
        "rationale": winner.rationale, "assumptions": winner.assumptions, "tests": tests[: config.tests_per_hotspot],
        "speedup": verdict.speedup_median, "ci_low": verdict.ci_low, "ci_high": verdict.ci_high,
    }


def _why_rejected(verdict: CriticVerdict) -> str:
    codes = {r.code for r in verdict.reject_reasons}
    if any("while being timed" in r.message or "longer than before" in r.message for r in verdict.reject_reasons):
        return "a change could not be timed: " + verdict.reject_reasons[0].message.partition(": ")[2][:300]
    if "tests_failed" in codes or "equivalence_failed" in codes:
        return "a change altered the behavior" + ("" if len(codes) == 1 else ", others were not faster")
    return "no measurable speedup" if codes else verdict.supervisor_summary or "nothing to try"


def _final_check(
    project: Workspace, baseline: Baseline, accepted: list[dict[str, Any]],
    verdicts: list[CriticVerdict], stats: dict[str, Any],
) -> None:
    """Re-run every test on the combined result; undo the newest change until all pass."""
    while accepted:
        runs = [project.run_suite("run", expected=baseline.passed, timeout=baseline.timeout) for _ in range(2)]
        problem = next((p for r in runs if (p := check_tests(r, baseline.passed))), "")
        if not problem:
            if any(r.parallel for r in runs):  # these times cannot be compared
                return
            after = {t: min(r.durations[t] for r in runs) for t in baseline.passed}
            stats["all_tests_s"] = {
                "before": round(sum(baseline.durations.values()), 4), "after": round(sum(after.values()), 4)}
            return
        change = accepted.pop()
        project.write(change["file"], change["old"])
        stats["warnings"].append(f"undid the change to {change['function']} in the final check: {problem}")
        for v in verdicts:
            if v.hotspot_id == change["hotspot_id"]:
                v.winner_candidate_id, v.gate3_passed = None, False
                v.supervisor_summary = f"rolled back: {problem}"


def _apply_to_repo(repo: Path, originals: dict[str, str], finals: dict[str, str], warnings: list[str]) -> bool:
    """Write the result to the user's repository, unless a file changed in the meantime."""
    for rel, old in originals.items():
        path = repo / rel
        if not path.is_file() or path.read_bytes() != old.encode("utf-8"):
            warnings.append(f"nothing was applied: {rel} changed while the optimizer was running")
            return False
    for rel, new in finals.items():
        temp = repo / f"{rel}.opt-tmp"
        temp.write_bytes(new.encode("utf-8"))
        temp.chmod((repo / rel).stat().st_mode)
        os.replace(temp, repo / rel)
    return True


def _plan_from_artifacts(
    artifacts_dir: Path, output_dir: Path, config: Config, strict: bool, router: ModelRouter | None
) -> tuple[int, OptimizationReport]:
    preflight = run_preflight(artifacts_dir, config=config, strict=strict)
    write_preflight_json(preflight, output_dir / "optimization_preflight.json")
    if not preflight.ready:
        return 1, merge_optimization_report(preflight=preflight, plan=None)
    _testing, baseline, graph, bundles = load_stage_context(artifacts_dir)
    items = draft_plan_items(bundles, graph, baseline, config)[: int(config.global_budget)]
    llm = router.complete_json if router and router.available else None
    plan = run_hotspot_analyst(items, baseline, graph, config, llm_callback=llm)
    _write_json(output_dir / "hotspot_plan.json", plan)
    return 0, merge_optimization_report(preflight=preflight, plan=plan, stage_stats={"mode": "plan_only"})
