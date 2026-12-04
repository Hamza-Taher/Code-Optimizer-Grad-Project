"""
Command line for the repository analyzer (phases 1-6).

    python -m repo_analyzer PATH                       # phases 1-2
    python -m repo_analyzer PATH --static-analysis     # + phase 3
    python -m repo_analyzer PATH --recipes             # + phase 4
    python -m repo_analyzer PATH --verify-recipes      # + phase 5 (needs Docker)
    python -m repo_analyzer PATH --profile             # + phase 6
    python -m repo_analyzer PATH --all                 # phases 1-6, one command

Dependencies between phases are resolved automatically:
    phase 5 needs phase 4, phase 6 needs phase 4.
Phase 6 uses phase 3 and phase 5 results when they were requested.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from .models import (
    DiscoveryResult,
    FilterResult,
    RecipeResult,
    StaticAnalysisResult,
)
from .phase1_filter import FilterOptions, filter_repo
from .phase2_discovery import discover
from .phase3_static_analysis import analyze_repository
from .phase4_recipe import extract_recipes
from .phase5_sandbox import SandboxResult, docker_available, verify_recipes
from .phase6_profile import (
    Profile,
    build_profile,
    write_llm_view,
    write_profile,
)

# Exit codes
EXIT_OK = 0
EXIT_NOT_READY = 1      # only with --strict: nothing was verified as runnable
EXIT_USAGE = 2          # bad input or missing requirement (path, Docker)
EXIT_FAILURE = 3        # unexpected error inside the pipeline


# =========================================================
# Output model
# =========================================================

class AnalyzeOutput(BaseModel):
    phase1: FilterResult
    phase2: DiscoveryResult
    phase3: Optional[StaticAnalysisResult] = None
    phase4: Optional[RecipeResult] = None
    phase5: Optional[SandboxResult] = None
    phase6: Optional[Profile] = None
    # Problems of the pipeline itself (a phase crashed, a phase was skipped).
    pipeline_warnings: list[str] = Field(default_factory=list)


# =========================================================
# Summary helpers
# =========================================================

def _lang_line(counts) -> str:
    if not counts:
        return "(none)"
    return ", ".join(f"{c.language}={c.count}" for c in counts)


def _summary(result: AnalyzeOutput) -> str:
    """Human-readable summary of every phase that ran."""
    p1, p2 = result.phase1, result.phase2

    lines = [
        f"Repository : {p1.root}",
        f"Fingerprint: {p1.fingerprint[:16]}... "
        f"({len(p1.files)} files kept, {p1.total_bytes:,} bytes)",
        "Skipped    : " + (
            ", ".join(f"{k}={v}" for k, v in p1.skipped_counts.items()) or "nothing"
        ),
        f"Languages  : {_lang_line(p2.languages)}",
    ]

    for sp in p2.sub_projects:
        manifests = ", ".join(sp.manifests) if sp.manifests else "no manifest"
        lines.append(
            f"Sub-project: {sp.path or '(root)'} [{manifests}] "
            f"files={len(sp.files)} langs={_lang_line(sp.languages)}"
        )

    for w in p1.warnings + p2.warnings:
        lines.append(f"Warning    : {w}")

    # ---- Phase 3 -------------------------------------------------------
    if result.phase3 is not None:
        facts = sum(len(f.ast_facts) for f in result.phase3.file_results)
        risks = [r for f in result.phase3.file_results for r in f.risks
                 if r.risk_type != "SyntaxError"]
        syntax = sum(1 for f in result.phase3.file_results
                     for r in f.risks if r.risk_type == "SyntaxError")
        lines += [
            "",
            "Phase 3: Static Analysis",
            f"  Files analyzed : {len(result.phase3.file_results)}",
            f"  Functions/classes: {facts}",
            f"  Security risks : {len(risks)}",
            f"  Syntax errors  : {syntax}",
        ]
        for w in result.phase3.warnings:
            lines.append(f"Warning    : {w}")

    # ---- Phase 4 -------------------------------------------------------
    if result.phase4 is not None:
        lines += ["", "Phase 4: Recipe Extraction"]
        for r in result.phase4.recipes:
            lines.append(
                f"Recipe     : {r.sub_project or '(root)'} "
                f"[{r.ecosystem}] confidence={r.confidence}"
            )
            lines += [f"  Install  : {c}" for c in r.install_commands]
            lines += [f"  Test     : {c}" for c in r.test_commands]
            lines += [f"  Evidence : {e}" for e in r.evidence]
        for w in result.phase4.warnings:
            lines.append(f"Warning    : {w}")

    # ---- Phase 5 -------------------------------------------------------
    if result.phase5 is not None:
        lines += ["", "Phase 5: Sandbox Verification"]
        for v in result.phase5.results:
            lines.append(
                f"Verification: {v.sub_project or '(root)'} status={v.status} "
                f"confidence={v.confidence} attempts={v.attempts}"
            )
            lines.append(f"  Tests collected: {v.tests_collected}")
            for step in v.steps:
                lines.append(
                    f"  Step: {step.name} exit={step.exit_code} "
                    f"duration={step.duration_s}s network={step.network}"
                )
            lines += [f"  Note: {n}" for n in v.notes]
        for w in result.phase5.warnings:
            lines.append(f"Warning    : {w}")

    # ---- Phase 6 -------------------------------------------------------
    if result.phase6 is not None:
        prof = result.phase6
        lines += [
            "",
            "Phase 6: Profile",
            f"  Schema version : {prof.schema_version}",
            f"  Handoff ready  : {prof.handoff.ready}",
        ]
        for sp in prof.sub_projects:
            lines.append(
                f"  {sp.id:<5} {sp.path or '(root)'} "
                f"confidence={sp.confidence} "
                f"verification={sp.verification.status}"
            )
        lines += [f"  Reason   : {r}" for r in prof.handoff.reasons]
        for w in prof.warnings:
            lines.append(f"Warning    : {w}")

    for w in result.pipeline_warnings:
        lines.append(f"Pipeline   : {w}")

    return "\n".join(lines)


# =========================================================
# Argument parser
# =========================================================

def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="repo_analyzer",
        description="Repository analyzer: phases 1-6.",
    )
    parser.add_argument("repo", type=Path, help="Path to the repository.")

    # Phase 1 options
    parser.add_argument("--exclude", action="append", default=[], metavar="PATTERN",
                        help="Gitignore-style pattern to skip (repeatable).")
    parser.add_argument("--max-bytes", type=int, default=FilterOptions.max_bytes,
                        help="Skip files larger than this size.")
    parser.add_argument("--no-gitignore", action="store_true",
                        help="Do not honor .gitignore files.")

    # Phase switches
    parser.add_argument("--static-analysis", action="store_true",
                        help="Run phase 3: static code analysis.")
    parser.add_argument("--recipes", action="store_true",
                        help="Run phase 4: recipe extraction.")
    parser.add_argument("--verify-recipes", action="store_true",
                        help="Run phase 5: verify recipes inside Docker. "
                             "This executes install code and imports test modules.")
    parser.add_argument("--profile", action="store_true",
                        help="Run phase 6: build the unified profile.")
    parser.add_argument("--all", action="store_true",
                        help="Run all phases (1-6). Needs Docker for phase 5.")

    # Outputs
    parser.add_argument("-o", "--out", type=Path,
                        help="Write the full JSON result to this file.")
    parser.add_argument("--json", action="store_true",
                        help="Print JSON instead of the text summary.")
    parser.add_argument("--profile-out", type=Path, default=Path("profile.json"),
                        help="Output path for the full phase 6 profile.")
    parser.add_argument("--llm-view-out", type=Path, default=Path("llm_view.json"),
                        help="Output path for the safe LLM view.")
    parser.add_argument("--strict", action="store_true",
                        help="Exit with code 1 if the profile is not ready for hand-off.")

    return parser.parse_args(argv)


# =========================================================
# Pipeline
# =========================================================

def run_analysis(
    repo: Path,
    options: FilterOptions,
    enable_phase3: bool = False,
    enable_phase4: bool = False,
    enable_phase5: bool = False,
    enable_phase6: bool = False,
    profile_out: Path | str = "profile.json",
    llm_view_out: Path | str = "llm_view.json",
) -> AnalyzeOutput:
    """
    Run the pipeline.

      Phase 1 filter          always
      Phase 2 discovery       always
      Phase 3 static analysis optional
      Phase 4 recipes         optional (forced by phase 5 and phase 6)
      Phase 5 sandbox         optional (Docker; forces phase 4)
      Phase 6 profile         optional (forces phase 4; uses 3 and 5 if present)

    A crash in phase 3 or phase 5 does not stop the run: the failure is
    recorded in `pipeline_warnings` and phase 6 still builds a profile
    from whatever data exists (with lower confidence).
    """
    pipeline_warnings: list[str] = []

    phase1 = filter_repo(repo, options)
    phase2 = discover(phase1)

    # Phase 3
    phase3: StaticAnalysisResult | None = None
    if enable_phase3:
        try:
            phase3 = analyze_repository(phase2)
        except Exception as exc:  # noqa: BLE001 - keep the pipeline alive
            pipeline_warnings.append(f"Phase 3 failed: {type(exc).__name__}: {exc}")

    # Phase 4 (prerequisite of phases 5 and 6)
    phase4: RecipeResult | None = None
    if enable_phase4 or enable_phase5 or enable_phase6:
        phase4 = extract_recipes(phase2)

    # Phase 5
    phase5: SandboxResult | None = None
    if enable_phase5:
        assert phase4 is not None
        try:
            phase5 = verify_recipes(discovery=phase2, recipes=phase4)
        except Exception as exc:  # noqa: BLE001
            pipeline_warnings.append(f"Phase 5 failed: {type(exc).__name__}: {exc}")

    # Phase 6
    phase6: Profile | None = None
    if enable_phase6:
        assert phase4 is not None
        phase6 = build_profile(
            discovery=phase2,
            recipes=phase4,
            sandbox=phase5,
            static=phase3,
        )
        for target in (Path(profile_out), Path(llm_view_out)):
            target.parent.mkdir(parents=True, exist_ok=True)
        write_profile(phase6, profile_out)
        write_llm_view(phase6, llm_view_out)

    return AnalyzeOutput(
        phase1=phase1,
        phase2=phase2,
        phase3=phase3,
        phase4=phase4,
        phase5=phase5,
        phase6=phase6,
        pipeline_warnings=pipeline_warnings,
    )


# =========================================================
# Main
# =========================================================

def main(argv: list[str] | None = None) -> int:
    args = parse_arguments(argv)

    # 1. Validate input before doing any work.
    if not args.repo.is_dir():
        print(f"error: '{args.repo}' is not a directory.", file=sys.stderr)
        return EXIT_USAGE

    # 2. Resolve which phases run.
    run3 = args.static_analysis or args.all
    run5 = args.verify_recipes or args.all
    run6 = args.profile or args.all
    run4 = args.recipes or args.all or run5 or run6

    if run5 and not docker_available():
        print("error: phase 5 needs Docker, but it is not installed or the Docker "
              "daemon is not running.\nStart Docker, or run without --verify-recipes / --all.",
              file=sys.stderr)
        return EXIT_USAGE

    # 3. Configure phase 1.
    options = FilterOptions(
        max_bytes=args.max_bytes,
        extra_ignore=tuple(args.exclude),
        use_gitignore=not args.no_gitignore,
    )

    # 4. Run the pipeline.
    try:
        result = run_analysis(
            repo=args.repo,
            options=options,
            enable_phase3=run3,
            enable_phase4=run4,
            enable_phase5=run5,
            enable_phase6=run6,
            profile_out=args.profile_out,
            llm_view_out=args.llm_view_out,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"error: analysis failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    # 5. Serialize and save.
    json_output = result.model_dump_json(indent=2, exclude_none=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json_output, encoding="utf-8")

    # 6. Display.
    print(json_output if args.json else _summary(result))

    # 7. Exit code (useful in CI).
    if args.strict and result.phase6 is not None and not result.phase6.handoff.ready:
        return EXIT_NOT_READY
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
