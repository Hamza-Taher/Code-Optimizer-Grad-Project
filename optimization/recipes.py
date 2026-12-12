"""Resolve install / test / profile / benchmark commands per ecosystem from profile.json."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from optimization.ecosystems import Ecosystem, detect_primary_ecosystem


@dataclass(frozen=True)
class EcosystemRecipe:
    ecosystem: Ecosystem
    install_commands: tuple[str, ...] = ()
    test_commands: tuple[str, ...] = ()
    profile_commands: tuple[str, ...] = ()
    benchmark_commands: tuple[str, ...] = ()
    smoke_test_commands: tuple[str, ...] = ()


_DEFAULT_RECIPES: dict[Ecosystem, EcosystemRecipe] = {
    "python": EcosystemRecipe(
        ecosystem="python",
        install_commands=("pip install -r requirements.txt", "pip install ."),
        test_commands=("pytest",),
        profile_commands=(
            "python -m cProfile -o profile.out -m pytest -q --tb=no",
        ),
        benchmark_commands=("python -m pytest -q --benchmark-only",),
        smoke_test_commands=("pytest -q --maxfail=1",),
    ),
    "node": EcosystemRecipe(
        ecosystem="node",
        install_commands=("npm ci", "npm install"),
        test_commands=("npm test",),
        profile_commands=("node --cpu-prof -e \"require('child_process').execSync('npm test',{stdio:'inherit'})\"",),
        benchmark_commands=("npm test -- --run",),
        smoke_test_commands=("npm test -- --run",),
    ),
    "java": EcosystemRecipe(
        ecosystem="java",
        install_commands=("mvn -q -DskipTests package",),
        test_commands=("mvn -q test",),
        profile_commands=("mvn -q test -DargLine=-XX:+FlightRecorder",),
        benchmark_commands=("mvn -q test",),
        smoke_test_commands=("mvn -q test -Dtest=*Smoke*",),
    ),
    "dotnet": EcosystemRecipe(
        ecosystem="dotnet",
        install_commands=("dotnet restore", "dotnet build --no-restore"),
        test_commands=("dotnet test --no-build",),
        profile_commands=("dotnet test --no-build --logger \"console;verbosity=minimal\"",),
        benchmark_commands=("dotnet test --no-build",),
        smoke_test_commands=("dotnet test --no-build --filter \"Category=Smoke\"",),
    ),
    "unknown": EcosystemRecipe(ecosystem="unknown"),
}


def recipe_from_profile_subproject(sp: dict[str, Any]) -> EcosystemRecipe:
    """Build recipe for one sub-project entry from phase-6 profile JSON."""
    eco: Ecosystem = detect_primary_ecosystem(
        sp.get("languages"),
        sp.get("manifests"),
    )
    base = _DEFAULT_RECIPES.get(eco, _DEFAULT_RECIPES["unknown"])
    installs = sp.get("install_commands")
    tests = sp.get("test_commands")
    install_commands = tuple(installs) if installs is not None else base.install_commands
    test_commands = tuple(tests) if tests is not None else base.test_commands
    return EcosystemRecipe(
        ecosystem=eco,
        install_commands=install_commands,
        test_commands=test_commands,
        profile_commands=base.profile_commands,
        benchmark_commands=base.benchmark_commands,
        smoke_test_commands=base.smoke_test_commands,
    )


@dataclass
class StageRecipes:
    """Recipes for the runnable sub-project used in optimization."""

    sub_project_id: str = "root"
    sub_project_path: str = ""
    recipes: dict[Ecosystem, EcosystemRecipe] = field(default_factory=dict)

    def primary(self) -> EcosystemRecipe:
        if "python" in self.recipes:
            return self.recipes["python"]
        if self.recipes:
            return next(iter(self.recipes.values()))
        return _DEFAULT_RECIPES["python"]


def load_stage_recipes(profile: dict[str, Any]) -> StageRecipes:
    subs = profile.get("sub_projects") or []
    runnable = (profile.get("handoff") or {}).get("runnable_sub_projects") or []
    chosen = None
    for sp in subs:
        if sp.get("path") in runnable or sp.get("verification", {}).get("status") == "verified":
            chosen = sp
            break
    if chosen is None and subs:
        chosen = subs[0]
    if chosen is None:
        return StageRecipes(recipes={"python": _DEFAULT_RECIPES["python"]})

    recipe = recipe_from_profile_subproject(chosen)
    return StageRecipes(
        sub_project_id=chosen.get("id", "root"),
        sub_project_path=chosen.get("path", ""),
        recipes={recipe.ecosystem: recipe},
    )