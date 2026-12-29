"""Stage 3 command line: python -m optimization path/to/repo"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from optimization.preflight import EXIT_NOT_READY
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import run_optimization_stage

EXIT_OK = 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m optimization",
        description="Find slow functions in a Python, JavaScript/TypeScript, Java or .NET project, "
                    "speed them up, and prove it with the project's own tests.",
    )
    p.add_argument("repo", type=Path, nargs="?", help="repository to optimize (it is only read, see --apply)")
    p.add_argument("--repo-path", type=Path, help="same as the positional argument")
    p.add_argument("--output-dir", type=Path, help="where to write results (default: the artifacts folder, "
                                                   "or ./optimization_output)")
    p.add_argument("--artifacts-dir", type=Path, help="optional results of earlier stages")
    p.add_argument("--apply", action="store_true", help="write the accepted changes to the repository")
    p.add_argument("--plan-only", action="store_true", help="only find and rank hotspots")
    p.add_argument("--subdir", default="", help="folder of the project inside the repository")
    p.add_argument("--language", choices=["python", "node", "java", "dotnet"], help="needed only if a folder holds "
                                                                                    "several kinds of projects")
    p.add_argument("--python", metavar="EXE", help="Python projects: use this Python, which already has the dependencies and "
                                                   "pytest, instead of installing them")
    p.add_argument("--test-args", "--pytest-args", metavar="ARGS",
                   help="extra arguments for the test command, e.g. --test-args=\"-m 'not slow'\"")
    p.add_argument("--timeout", type=int, default=900, help="limit in seconds for one test run (default: 900)")
    p.add_argument("--max-minutes", type=float, default=60, help="time for trying changes (default: 60)")
    p.add_argument("--strict", action="store_true", help="without a repository: require profiler bundles")
    p.add_argument("--skip-human-approval", action="store_true", help="also change security-related functions")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo = args.repo or args.repo_path
    if repo is None and args.artifacts_dir is None:
        parser.error("give the path of a repository")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    code, report = run_optimization_stage(
        args.artifacts_dir,
        repo_path=repo,
        output_dir=args.output_dir,
        plan_only=args.plan_only,
        strict=args.strict,
        skip_human_approval=args.skip_human_approval,
        subdir=args.subdir,
        python=args.python,
        language=args.language,
        test_args=shlex.split(args.test_args) if args.test_args else None,
        timeout=args.timeout,
        config=OptimizationStageConfig(max_minutes=args.max_minutes),
        apply=args.apply,
        log=lambda msg: print(msg, flush=True),
    )
    if code != 0:
        print("Cannot optimize this project:", file=sys.stderr)
        for reason in report.preflight.blocked_reasons if report.preflight else []:
            print(f"- {reason}", file=sys.stderr)
        return EXIT_NOT_READY

    stats = report.stage_stats
    for warning in stats.get("warnings", []):
        print(f"warning: {warning}")
    out = (args.output_dir or args.artifacts_dir or Path("optimization_output")).resolve()
    if stats.get("mode") == "plan_only":
        print(f"{len(report.plan.items)} hotspot(s) ranked. See {out / 'hotspot_plan.json'}")
    else:
        print(f"{stats['accepted']} of {stats['hotspots_processed']} hotspot(s) improved. "
              f"See {out / 'optimization_summary.md'}")
        if stats["accepted"]:
            print("The changes were written to your repository." if stats.get("applied")
                  else f"Your repository was not changed. To use the result: git apply \"{out / 'optimized.patch'}\"")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
