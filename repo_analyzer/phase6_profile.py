"""
phase6_profile.py - Phase 6: Profile generation.

Goal: merge everything the earlier phases learned into ONE profile with a fixed schema,
give every sub-project an evidence-based confidence, and produce a second, "safe facts
only" view that can be shown to an LLM.

Inputs : DiscoveryResult (P2), RecipeResult (P4), SandboxResult (P5), and optionally
         StaticAnalysisResult (P3).
Outputs: Profile        - the full record, handed off to the Step 0 baseline agent.
         to_llm_view()  - a reduced dict with NO text that came from the repository.

Read-only and deterministic: no execution, no clock, no randomness. The same inputs
always give the same JSON.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .models import DiscoveryResult, RecipeResult, StaticAnalysisResult
from .phase2_discovery import MANIFEST_LANGUAGE, SUFFIX_LANGUAGE
from .phase5_sandbox import _INSTALL_ALLOWED, _TEST_ALLOWED, SandboxResult

# =========================================================================== #
# Schema (version it: the baseline agent can check this before reading anything)
# =========================================================================== #

SCHEMA_VERSION = "1.0"

Confidence = Literal["high", "medium", "low"]
VerificationStatus = Literal["verified", "partial", "failed", "skipped", "not_run"]
EvidenceKind = Literal[
    "no_recipe",
    "install_file_found",
    "test_files_found",
    "sandbox_not_run",
    "sandbox_install_ok",
    "sandbox_install_failed",
    "sandbox_tests_listed",
    "sandbox_no_tests",
    "retry_used",
]

_RANK = {"low": 0, "medium": 1, "high": 2}

# Only values from this fixed set may reach the LLM view. Extend it when Phase 3 learns new risks.
KNOWN_RISK_TYPES = frozenset({
    "Dangerous Execution", "Command Injection", "Buffer Overflow", "Unsafe Block",
})
KNOWN_ECOSYSTEMS = frozenset({"python", "unknown"})
KNOWN_LANGUAGES = frozenset(SUFFIX_LANGUAGE.values()) | frozenset(MANIFEST_LANGUAGE.values())

class Evidence(BaseModel):
    kind: EvidenceKind
    supports: bool                       # True = backs the recipe, False = weakens it
    detail: str = ""                     # fixed wording and numbers only, never repo text

class StaticSummary(BaseModel):
    python_files_analyzed: int = 0
    functions: int = 0
    classes: int = 0
    syntax_error_files: int = 0          # parse failures are NOT security risks
    risk_counts: dict[str, int] = Field(default_factory=dict)

class Verification(BaseModel):
    status: VerificationStatus = "not_run"
    tests_collected: int | None = None
    attempts: int = 0

class SubProjectProfile(BaseModel):
    id: str                              # "root", "sp1", "sp2" ... opaque, safe to show an LLM
    path: str                            # real path, from the repo (do NOT show to an LLM)
    languages: dict[str, int] = Field(default_factory=dict)
    manifests: list[str] = Field(default_factory=list)
    file_count: int = 0
    ecosystem: str = "unknown"
    install_commands: list[str] = Field(default_factory=list)
    test_commands: list[str] = Field(default_factory=list)
    verification: Verification = Field(default_factory=Verification)
    confidence: Confidence = "low"
    evidence: list[Evidence] = Field(default_factory=list)
    static: StaticSummary = Field(default_factory=StaticSummary)

class Handoff(BaseModel):
    ready: bool                                          # is there anything the baseline agent can run?
    runnable_sub_projects: list[str] = Field(default_factory=list)   # paths verified in the sandbox
    reasons: list[str] = Field(default_factory=list)

class Profile(BaseModel):
    schema_version: str = SCHEMA_VERSION
    root: str
    fingerprint: str                                     # same value as Phases 1, 2, 4, 5
    languages: dict[str, int] = Field(default_factory=dict)
    sub_projects: list[SubProjectProfile] = Field(default_factory=list)
    handoff: Handoff
    warnings: list[str] = Field(default_factory=list)

# =========================================================================== #
# Evidence-based confidence
# =========================================================================== #

def _cap(value: str, ceiling: Confidence) -> Confidence:
    """Never rise above `ceiling`. Unknown values count as low."""
    return value if value in _RANK and _RANK[value] <= _RANK[ceiling] else (  # type: ignore[return-value]
        ceiling if value in _RANK else "low")

def _judge(recipe, vr) -> tuple[Confidence, list[Evidence]]:
    """Confidence comes from what the sandbox MEASURED. Without that it is capped at medium."""
    if recipe is None:
        return "low", [Evidence(kind="no_recipe", supports=False, detail="no recipe support for this sub-project")]

    ev = [
        Evidence(kind="install_file_found", supports=bool(recipe.install_commands),
                 detail="an install command was derived" if recipe.install_commands else "no install command derived"),
        Evidence(kind="test_files_found", supports=bool(recipe.test_commands),
                 detail="a test command was derived" if recipe.test_commands else "no test command derived"),
    ]

    status = vr.status if vr is not None else "not_run"
    if status in ("not_run", "skipped"):
        ev.append(Evidence(kind="sandbox_not_run", supports=False, detail="recipe was never verified"))
        return _cap(str(recipe.confidence), "medium"), ev        # unverified can never be high

    if status == "failed":
        ev.append(Evidence(kind="sandbox_install_failed", supports=False, detail="sandbox install or listing failed"))
        confidence: Confidence = "low"
    else:
        ev.append(Evidence(kind="sandbox_install_ok", supports=True, detail="installed in the sandbox"))
        if status == "verified":
            ev.append(Evidence(kind="sandbox_tests_listed", supports=True,
                               detail=f"{vr.tests_collected} tests listed"))
            confidence = "high"
        else:
            ev.append(Evidence(kind="sandbox_no_tests", supports=False, detail="no tests could be listed"))
            confidence = "medium"

    if vr.attempts > 1:
        ev.append(Evidence(kind="retry_used", supports=status == "verified", detail="needed a revised recipe"))
    return confidence, ev

# =========================================================================== #
# Building the profile
# =========================================================================== #

def _static_by_subproject(discovery: DiscoveryResult, static: StaticAnalysisResult | None) -> dict[str, StaticSummary]:
    """Group Phase 3's flat per-file results by sub-project (the join Phase 3 itself did not do)."""
    out = {sp.path: StaticSummary() for sp in discovery.sub_projects}
    if static is None:
        return out
    owner = {f: sp.path for sp in discovery.sub_projects for f in sp.files}
    for fr in static.file_results:
        path = owner.get(fr.file_path)
        if path is None:
            continue
        s = out[path]
        if fr.file_path.lower().endswith((".py", ".pyi")):
            s.python_files_analyzed += 1
        for fact in fr.ast_facts:
            if fact.node_type == "FunctionDef":
                s.functions += 1
            elif fact.node_type == "ClassDef":
                s.classes += 1
        for risk in fr.risks:
            if risk.risk_type == "SyntaxError":
                s.syntax_error_files += 1
            else:
                s.risk_counts[risk.risk_type] = s.risk_counts.get(risk.risk_type, 0) + 1
    return out

def build_profile(
    discovery: DiscoveryResult,
    recipes: RecipeResult,
    sandbox: SandboxResult | None = None,
    static: StaticAnalysisResult | None = None,
) -> Profile:
    """Merge phases 2-5 into one Profile. Phase 3 and Phase 5 are optional."""
    warnings: list[str] = [*discovery.warnings, *recipes.warnings]

    # Phase 5 is optional: only read it when it exists.
    fingerprints = {discovery.fingerprint, recipes.fingerprint}
    if sandbox is not None:
        warnings.extend(sandbox.warnings)
        fingerprints.add(sandbox.fingerprint)
    else:
        warnings.append("Phase 5 was not run; verification data is unavailable.")

    if len(fingerprints) > 1:
        warnings.append(
            "Fingerprint mismatch between phases: results come from different "
            "file sets (stale data)."
        )
    if static is None:
        warnings.append("No static analysis supplied; static summaries are empty.")

    recipe_by_path = {r.sub_project: r for r in recipes.recipes}
    verified_by_path = (
        {v.sub_project: v for v in sandbox.results} if sandbox is not None else {}
    )
    static_by_path = _static_by_subproject(discovery, static)

    subs: list[SubProjectProfile] = []
    n = 0
    for sp in discovery.sub_projects:
        if sp.path == "":
            sid = "root"
        else:
            n += 1
            sid = f"sp{n}"
        recipe = recipe_by_path.get(sp.path)
        vr = verified_by_path.get(sp.path)
        used = vr.recipe if (vr is not None and vr.recipe is not None) else recipe  # revised recipe wins
        confidence, evidence = _judge(recipe, vr)

        subs.append(SubProjectProfile(
            id=sid,
            path=sp.path,
            languages={lc.language: lc.count for lc in sp.languages},
            manifests=sorted(sp.manifests),
            file_count=len(sp.files),
            ecosystem=used.ecosystem if used is not None else "unknown",
            install_commands=list(used.install_commands) if used is not None else [],
            test_commands=list(used.test_commands) if used is not None else [],
            verification=Verification(
                status=vr.status if vr is not None else "not_run",
                tests_collected=vr.tests_collected if vr is not None else None,
                attempts=vr.attempts if vr is not None else 0,
            ),
            confidence=confidence,
            evidence=evidence,
            static=static_by_path.get(sp.path, StaticSummary()),
        ))

    runnable = [s.path for s in subs if s.verification.status == "verified"]
    partial = [s for s in subs if s.verification.status == "partial"]
    reasons: list[str] = []
    if not runnable:
        reasons.append("no sub-project was fully verified in the sandbox")
    if partial:
        reasons.append(f"{len(partial)} sub-project(s) installed but no tests could be listed")

    return Profile(
        root=discovery.root,
        fingerprint=discovery.fingerprint,
        languages={lc.language: lc.count for lc in discovery.languages},
        sub_projects=subs,
        handoff=Handoff(ready=bool(runnable), runnable_sub_projects=runnable, reasons=reasons),
        warnings=warnings,
    )

# =========================================================================== #
# LLM view: safe facts only
# =========================================================================== #

def _allowed_install(cmd: str) -> bool:
    return any(p.fullmatch(cmd) for p in _INSTALL_ALLOWED)

def to_llm_view(profile: Profile) -> dict:
    """A reduced copy that contains only numbers, fixed enums and allowlisted commands.

    Deliberately LEFT OUT because the repository controls the text: paths, manifest names,
    function/class names, risk messages, free-text evidence and warnings. Each value that
    is kept is re-checked against a fixed set, so repo text cannot slip in by accident.
    """
    ids = {s.path: s.id for s in profile.sub_projects}
    subs = []
    for s in profile.sub_projects:
        subs.append({
            "id": s.id,
            "languages": {k: v for k, v in sorted(s.languages.items()) if k in KNOWN_LANGUAGES},
            "file_count": s.file_count,
            "ecosystem": s.ecosystem if s.ecosystem in KNOWN_ECOSYSTEMS else "unknown",
            "install_commands": [c for c in s.install_commands if _allowed_install(c)],
            "test_commands": [c for c in s.test_commands if c in _TEST_ALLOWED],
            "verification": {
                "status": s.verification.status,
                "tests_collected": s.verification.tests_collected,
                "attempts": s.verification.attempts,
            },
            "confidence": s.confidence,
            "evidence": [{"kind": e.kind, "supports": e.supports} for e in s.evidence],
            "static": {
                "python_files_analyzed": s.static.python_files_analyzed,
                "functions": s.static.functions,
                "classes": s.static.classes,
                "syntax_error_files": s.static.syntax_error_files,
                "risk_counts": {k: v for k, v in sorted(s.static.risk_counts.items()) if k in KNOWN_RISK_TYPES},
            },
        })
    return {
        "schema_version": profile.schema_version,
        "languages": {k: v for k, v in sorted(profile.languages.items()) if k in KNOWN_LANGUAGES},
        "sub_projects": subs,
        "handoff": {
            "ready": profile.handoff.ready,
            "runnable_sub_projects": [ids[p] for p in profile.handoff.runnable_sub_projects if p in ids],
        },
        "warning_count": len(profile.warnings),
    }

# =========================================================================== #
# Output
# =========================================================================== #

def write_profile(profile: Profile, path: Path | str) -> None:
    Path(path).write_text(profile.model_dump_json(indent=2), encoding="utf-8")

def write_llm_view(profile: Profile, path: Path | str) -> None:
    Path(path).write_text(json.dumps(to_llm_view(profile), indent=2, sort_keys=True), encoding="utf-8")

