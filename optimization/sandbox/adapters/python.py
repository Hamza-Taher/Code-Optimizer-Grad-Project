"""Python: cProfile, pytest, subprocess timing benchmarks."""

from __future__ import annotations

import cProfile
import pstats
import time
from io import StringIO
from pathlib import Path

from optimization.models import ProfilerBundle, ProfilerSymbolRow
from optimization.recipes import EcosystemRecipe
from optimization.sandbox.adapters.base import EcosystemAdapter
from optimization.sandbox.runner import StepResult, run_shell_command


class PythonAdapter(EcosystemAdapter):
    ecosystem = "python"

    def run_install(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        if not recipe.install_commands:
            return StepResult(ok=True, stdout="skip install (no commands)")
        last = StepResult(ok=True, stdout="skip install")
        for cmd in recipe.install_commands:
            req = Path(cwd) / "requirements.txt"
            if "requirements.txt" in cmd and not req.is_file():
                continue
            last = run_shell_command("python", "install", cmd, cwd=str(cwd), timeout=600)
            if not last.ok:
                return last
        return last

    def run_smoke_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.smoke_test_commands[0] if recipe.smoke_test_commands else "pytest -q --maxfail=1"
        return run_shell_command("python", "smoke", cmd, cwd=str(cwd), timeout=300)

    def run_full_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.test_commands[0] if recipe.test_commands else "pytest"
        return run_shell_command("python", "full_test", cmd, cwd=str(cwd), timeout=900)

    def capture_profiler_bundle(self, recipe: EcosystemRecipe, cwd: Path, run_id: str) -> ProfilerBundle:
        sym_rows: list[ProfilerSymbolRow] = []
        profiler = cProfile.Profile()
        profiler.enable()
        cmd = recipe.test_commands[0] if recipe.test_commands else "pytest -q"
        run_shell_command("python", "full_test", cmd, cwd=str(cwd), timeout=300)
        profiler.disable()
        stream = StringIO()
        stats = pstats.Stats(profiler, stream=stream)
        stats.sort_stats("cumulative")
        stats.print_stats(30)
        total = 0.0
        for func, (_cc, _nc, tt, _ct, _callers) in stats.stats.items():
            total += tt
        for func, (_cc, _nc, tt, _ct, _callers) in stats.stats.items():
            filename, lineno, fn_name = func
            if total <= 0:
                continue
            pct = (tt / total) * 100.0
            if pct < 0.5:
                continue
            sym = f"sym_{Path(filename).name}:{fn_name}"
            sym_rows.append(
                ProfilerSymbolRow(
                    symbol_id=sym,
                    file_id=f"f_{Path(filename).name}",
                    inclusive_pct=round(pct, 3),
                    sample_count=int(_cc or 0),
                )
            )
        sym_rows.sort(key=lambda r: r.inclusive_pct, reverse=True)
        return ProfilerBundle(run_id=run_id, symbols=sym_rows[:40])

    def measure_benchmark_samples(
        self,
        recipe: EcosystemRecipe,
        cwd: Path,
        benchmark_key: str,
        *,
        iterations: int,
        warmup: int,
    ) -> list[float]:
        cmd = recipe.test_commands[0] if recipe.test_commands else "pytest -q"
        samples: list[float] = []
        for i in range(warmup + iterations):
            start = time.perf_counter()
            result = run_shell_command("python", "benchmark", cmd, cwd=str(cwd), timeout=300)
            elapsed = time.perf_counter() - start
            if i >= warmup and result.ok:
                samples.append(elapsed)
        return samples