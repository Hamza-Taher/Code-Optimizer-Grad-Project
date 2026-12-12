"""Java: Maven/Gradle test and wall-clock profiler proxy."""

from __future__ import annotations

import time
from pathlib import Path

from optimization.models import ProfilerBundle, ProfilerSymbolRow
from optimization.recipes import EcosystemRecipe
from optimization.sandbox.adapters.base import EcosystemAdapter
from optimization.sandbox.runner import StepResult, run_shell_command


class JavaAdapter(EcosystemAdapter):
    ecosystem = "java"

    def _detect_tool(self, cwd: Path) -> tuple[str, str]:
        if (cwd / "pom.xml").is_file():
            return "mvn", "mvn -q test"
        if (cwd / "build.gradle").is_file() or (cwd / "build.gradle.kts").is_file():
            return "gradle", "./gradlew test" if (cwd / "gradlew").is_file() else "gradle test"
        return "mvn", "mvn -q test"

    def run_install(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        for cmd in recipe.install_commands:
            if not (cwd / "pom.xml").is_file() and "mvn" in cmd:
                continue
            last = run_shell_command("java", "install", cmd, cwd=str(cwd), timeout=900)
            if not last.ok:
                return last
        return StepResult(ok=True, stdout="install skipped or ok")

    def run_smoke_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        _tool, default = self._detect_tool(cwd)
        cmd = recipe.smoke_test_commands[0] if recipe.smoke_test_commands else default
        return run_shell_command("java", "smoke", cmd, cwd=str(cwd), timeout=900)

    def run_full_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        _tool, default = self._detect_tool(cwd)
        cmd = recipe.test_commands[0] if recipe.test_commands else default
        return run_shell_command("java", "full_test", cmd, cwd=str(cwd), timeout=900)

    def capture_profiler_bundle(self, recipe: EcosystemRecipe, cwd: Path, run_id: str) -> ProfilerBundle:
        _tool, default = self._detect_tool(cwd)
        cmd = recipe.profile_commands[0] if recipe.profile_commands else default
        start = time.perf_counter()
        result = run_shell_command("java", "profile", cmd, cwd=str(cwd), timeout=900)
        wall = time.perf_counter() - start
        sym_rows = [
            ProfilerSymbolRow(
                symbol_id="sym_mvn_test_wall",
                file_id="f_pom.xml" if (cwd / "pom.xml").is_file() else "f_build.gradle",
                inclusive_pct=100.0 if result.ok else 10.0,
                sample_count=int(wall * 1000),
            )
        ]
        return ProfilerBundle(run_id=run_id, symbols=sym_rows)

    def measure_benchmark_samples(
        self,
        recipe: EcosystemRecipe,
        cwd: Path,
        benchmark_key: str,
        *,
        iterations: int,
        warmup: int,
    ) -> list[float]:
        _tool, default = self._detect_tool(cwd)
        cmd = recipe.test_commands[0] if recipe.test_commands else default
        samples: list[float] = []
        for i in range(warmup + iterations):
            start = time.perf_counter()
            result = run_shell_command("java", "benchmark", cmd, cwd=str(cwd), timeout=900)
            elapsed = time.perf_counter() - start
            if i >= warmup and result.ok:
                samples.append(elapsed)
        return samples