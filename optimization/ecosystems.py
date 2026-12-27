"""Languages Stage 3 can optimize, and how to recognize their projects."""

from __future__ import annotations

from typing import Literal

Ecosystem = Literal["python", "node", "java", "dotnet", "unknown"]

SUPPORTED_ECOSYSTEMS: frozenset[str] = frozenset({"python", "node", "java", "dotnet"})

_SUFFIX_ECOSYSTEM: dict[str, Ecosystem] = {
    ".py": "python",
    ".js": "node",
    ".mjs": "node",
    ".cjs": "node",
    ".ts": "node",
    ".tsx": "node",
    ".jsx": "node",
    ".java": "java",
    ".cs": "dotnet",
}

_MANIFEST_ECOSYSTEM: dict[str, Ecosystem] = {
    "requirements.txt": "python",
    "pyproject.toml": "python",
    "setup.py": "python",
    "package.json": "node",
    "pom.xml": "java",
    "build.gradle": "java",
    "build.gradle.kts": "java",
    "go.mod": "unknown",
    "Cargo.toml": "unknown",
    "*.sln": "dotnet",
    "*.csproj": "dotnet",
}


def ecosystem_from_file(path: str) -> Ecosystem:
    normalized = path.replace("\\", "/")
    name = normalized.rsplit("/", 1)[-1].lower()
    for manifest, eco in _MANIFEST_ECOSYSTEM.items():
        if manifest.startswith("*"):
            if name.endswith(manifest[1:]):
                return eco
        elif name == manifest:
            return eco
    for suffix, eco in _SUFFIX_ECOSYSTEM.items():
        if normalized.endswith(suffix):
            return eco
    return "unknown"


def detect_primary_ecosystem(languages: dict[str, int] | None, manifests: list[str] | None) -> Ecosystem:
    if manifests:
        for m in manifests:
            eco = ecosystem_from_file(m)
            if eco != "unknown":
                return eco
    if languages:
        top = max(languages, key=lambda k: languages[k], default="")
        mapping = {
            "Python": "python",
            "JavaScript": "node",
            "TypeScript": "node",
            "Java": "java",
            "C#": "dotnet",
        }
        if top in mapping:
            return mapping[top]  # type: ignore[return-value]
    return "python"