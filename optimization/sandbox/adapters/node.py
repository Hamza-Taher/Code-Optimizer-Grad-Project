"""Node.js / TypeScript: npm test, wall-clock benchmark sampling."""

from __future__ import annotations

import json
import time
from pathlib import Path

from optimization.models import ProfilerBundle, ProfilerSymbolRow
from optimization.recipes import EcosystemRecipe
from optimization.sandbox.adapters.base import EcosystemAdapter
from optimization.sandbox.runner import StepResult, run_shell_command


class NodeAdapter(EcosystemAdapter):
    ecosystem = "node"

    def run_install(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        if not (cwd / "package.json").is_file():
            return StepResult(ok=False, stderr="missing package.json", exit_code=2)
        for cmd in recipe.install_commands:
            last = run_shell_command("node", "install", cmd, cwd=str(cwd), timeout=600)
            if not last.ok:
                return last
        return last

    def run_smoke_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.smoke_test_commands[0] if recipe.smoke_test_commands else "npm test"
        return run_shell_command("node", "smoke", cmd, cwd=str(cwd), timeout=300)

    def run_full_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        cmd = recipe.test_commands[0] if recipe.test_commands else "npm test"
        return run_shell_command("node", "full_test", cmd, cwd=str(cwd), timeout=900)

    def capture_profiler_bundle(self, recipe: EcosystemRecipe, cwd: Path, run_id: str) -> ProfilerBundle:
        cmd = recipe.test_commands[0] if recipe.test_commands else "npm test"
        start = time.perf_counter()
        result = run_shell_command("node", "profile", cmd, cwd=str(cwd), timeout=300)
        wall = time.perf_counter() - start
        sym_rows: list[ProfilerSymbolRow] = []
        if result.ok:
            sym_rows.append(
                ProfilerSymbolRow(
                    symbol_id="sym_npm_test_wall",
                    file_id="f_package.json",
                    inclusive_pct=100.0,
                    sample_count=1,
                )
            )
        _ = wall
        prof_files = list(cwd.glob("*.cpuprofile"))
        if prof_files:
            try:
                data = json.loads(prof_files[0].read_text(encoding="utf-8"))
                nodes = data.get("nodes") or []
                total = sum(n.get("hitCount", 0) for n in nodes) or 1
                for n in nodes[:25]:
                    name = n.get("callFrame", {}).get("functionName") or "anonymous"
                    hits = n.get("hitCount", 0)
                    if hits <= 0:
                        continue
                    sym_rows.append(
                        ProfilerSymbolRow(
                            symbol_id=f"sym_{name}",
                            file_id="f_js",
                            inclusive_pct=round(100.0 * hits / total, 3),
                            sample_count=hits,
                        )
                    )
            except (json.JSONDecodeError, OSError):
                pass
        return ProfilerBundle(run_id=run_id, symbols=sym_rows or [
            ProfilerSymbolRow(symbol_id="sym_node_fallback", file_id="f_index.js", inclusive_pct=50.0)
        ])

    def measure_benchmark_samples(
        self,
        recipe: EcosystemRecipe,
        cwd: Path,
        benchmark_key: str,
        *,
        iterations: int,
        warmup: int,
    ) -> list[float]:
        cmd = recipe.benchmark_commands[0] if recipe.benchmark_commands else "npm test"
        samples: list[float] = []
        for i in range(warmup + iterations):
            start = time.perf_counter()
            result = run_shell_command("node", "benchmark", cmd, cwd=str(cwd), timeout=300)
            elapsed = time.perf_counter() - start
            if i >= warmup and result.ok:
                samples.append(elapsed)
        return samples