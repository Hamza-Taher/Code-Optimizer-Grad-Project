"""Per-ecosystem command allowlists by sandbox mode."""

from __future__ import annotations

from typing import Literal

from optimization.ecosystems import Ecosystem

SandboxMode = Literal["profile", "smoke", "full_test", "benchmark", "install"]

_ALLOW: dict[Ecosystem, dict[SandboxMode, set[str]]] = {
    "python": {
        "install": {"pip", "python", "python3"},
        "profile": {"python", "python3", "py-spy"},
        "smoke": {"pytest", "python", "python3"},
        "full_test": {"pytest", "python", "python3"},
        "benchmark": {"pytest", "python", "python3", "hyperfine"},
    },
    "node": {
        "install": {"npm", "npx", "node", "pnpm", "yarn"},
        "profile": {"node", "npm", "npx"},
        "smoke": {"npm", "npx", "node", "vitest"},
        "full_test": {"npm", "npx", "node", "vitest"},
        "benchmark": {"npm", "npx", "node", "vitest"},
    },
    "java": {
        "install": {"mvn", "mvnw", "gradle", "gradlew", "java"},
        "profile": {"mvn", "mvnw", "java"},
        "smoke": {"mvn", "mvnw", "gradle", "gradlew"},
        "full_test": {"mvn", "mvnw", "gradle", "gradlew"},
        "benchmark": {"mvn", "mvnw"},
    },
    "dotnet": {
        "install": {"dotnet"},
        "profile": {"dotnet"},
        "smoke": {"dotnet"},
        "full_test": {"dotnet"},
        "benchmark": {"dotnet"},
    },
    "unknown": {
        "install": set(),
        "profile": set(),
        "smoke": set(),
        "full_test": set(),
        "benchmark": set(),
    },
}


def allowed_commands(ecosystem: Ecosystem, mode: SandboxMode) -> set[str]:
    eco = ecosystem if ecosystem in _ALLOW else "unknown"
    return set(_ALLOW[eco].get(mode, set()))


def validate_argv(ecosystem: Ecosystem, mode: SandboxMode, argv: list[str]) -> tuple[bool, str]:
    if not argv:
        return False, "empty argv"
    allowed = allowed_commands(ecosystem, mode)
    if argv[0].lower() not in {a.lower() for a in allowed}:
        return False, f"command {argv[0]!r} not allowed for {ecosystem}/{mode}"
    return True, ""