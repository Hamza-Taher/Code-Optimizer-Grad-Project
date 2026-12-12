"""Stage 3 CLI: full optimization stage via stage_runner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from optimization.gateway.router import ModelRouter
from optimization.preflight import EXIT_NOT_READY
from optimization.stage_config import OptimizationStageConfig
from optimization.stage_runner import run_optimization_stage

EXIT_OK = 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m optimization", description="Stage 3 optimization")
    p.add_argument("--artifacts-dir", type=Path, required=True, help="Directory with stage JSON artifacts")
    p.add_argument("--repo-path", type=Path, default=None, help="Repository path for O0 capture and O2/O3")
    p.add_argument("--output-dir", type=Path, default=None, help="Write reports here (defaults to artifacts-dir)")
    p.add_argument("--plan-only", action="store_true", help="Run through O1 only")
    p.add_argument("--strict", action="store_true", help="Require profiler bundles count >= min_profiler_runs")
    p.add_argument(
        "--skip-human-approval",
        action="store_true",
        help="Process hotspots flagged requires_human_approval",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    router = ModelRouter(None)
    code, _report = run_optimization_stage(
        args.artifacts_dir,
        repo_path=args.repo_path,
        output_dir=args.output_dir,
        config=OptimizationStageConfig(),
        plan_only=args.plan_only,
        strict=args.strict,
        skip_human_approval=args.skip_human_approval,
        router=router,
    )
    return EXIT_OK if code == 0 else EXIT_NOT_READY


if __name__ == "__main__":
    sys.exit(main())