"""Base protocol for ecosystem sandbox adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from optimization.models import ProfilerBundle, ProfilerSymbolRow
from optimization.recipes import EcosystemRecipe
from optimization.sandbox.runner import StepResult


class EcosystemAdapter(ABC):
    ecosystem: str

    @abstractmethod
    def run_install(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        ...

    @abstractmethod
    def run_smoke_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        ...

    @abstractmethod
    def run_full_tests(self, recipe: EcosystemRecipe, cwd: Path) -> StepResult:
        ...

    @abstractmethod
    def capture_profiler_bundle(self, recipe: EcosystemRecipe, cwd: Path, run_id: str) -> ProfilerBundle:
        ...

    @abstractmethod
    def measure_benchmark_samples(
        self,
        recipe: EcosystemRecipe,
        cwd: Path,
        benchmark_key: str,
        *,
        iterations: int,
        warmup: int,
    ) -> list[float]:
        ...