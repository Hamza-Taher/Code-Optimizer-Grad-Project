""".NET: dotnet restore/build/test."""

from __future__ import annotations

import time
from pathlib import Path

from optimization.models import ProfilerBundle, ProfilerSymbolRow
from optimization.recipes import EcosystemRecipe
from optimization.sandbox.adapters.base import EcosystemAdapter
from optimization.sandbox.runner import StepResult, run_shell_command


class DotnetAdapter(EcosystemAdapter):
    ecosystem = "dotnet"

    def run_install(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        sln = list(cwd.glob("*.sln"))
        csproj = list(cwd.glob("*.csproj"))
        if not sln and not csproj:
            return StepResult(ok=False, stderr="no .sln or .csproj", exit_code=2)
        for cmd in recipe.install_commands:
            last = run_shell_command("dotnet", "install", cmd, cwd=str(cwd), timeout=600)
            if not last.ok:
                return last
        return last

    def run_smoke_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.smoke_test_commands[0] if recipe.smoke_test_commands else "dotnet test --no-build"
        return run_shell_command("dotnet", "smoke", cmd, cwd=str(cwd), timeout=600)

    def run_full_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.test_commands[0] if recipe.test_commands else "dotnet test --no-build"
        return run_shell_command("dotnet", "full_test", cmd, cwd=str(cwd), timeout=900)

    def capture_profiler_bundle(self, recipe: EcosystemRecipe, cwd: Path, run_id: str) -> ProfilerBundle:
        cmd = recipe.test_commands[0] if recipe.test_commands else "dotnet test --no-build"
        start = time.perf_counter()
        result = run_shell_command("dotnet", "profile", cmd, cwd=str(cwd), timeout=900)
        wall = time.perf_counter() - start
        return ProfilerBundle(
            run_id=run_id,
            symbols=[
                ProfilerSymbolRow(
                    symbol_id="sym_dotnet_test_wall",
                    file_id="f_project",
                    inclusive_pct=100.0 if result.ok else 5.0,
                    sample_count=int(wall * 1000),
                )
            ],
        )

    def measure_benchmark_samples(
        self,
        recipe: EcosystemRecipe,
        cwd: Path,
        benchmark_key: str,
        *,
        iterations: int,
        warmup: int,
    ) -> list[float]:
        cmd = recipe.test_commands[0] if recipe.test_commands else "dotnet test --no-build"
        samples: list[float] = []
        for i in range(warmup + iterations):
            start = time.perf_counter()
            result = run_shell_command("dotnet", "benchmark", cmd, cwd=str(cwd), timeout=900)
            elapsed = time.perf_counter() - start
            if i >= warmup and result.ok:
                samples.append(elapsed)
        return samples