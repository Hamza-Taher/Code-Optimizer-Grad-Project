"""O3-A full test suite and equivalence checks in workspace."""

from __future__ import annotations

import hashlib
from pathlib import Path

from optimization.models import CandidateBatch, HotspotPlanItem, PatchCandidate, TestingReport
from optimization.patch_apply import apply_file_content, apply_unified_diff
from optimization.recipes import StageRecipes
from optimization.sandbox.adapters.registry import get_adapter
from optimization.workspace import OptimizationWorkspace


def _stdout_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_correctness_for_candidate(
    candidate: PatchCandidate,
    repo_path: Path,
    recipes: StageRecipes,
    testing: TestingReport,
) -> tuple[bool, bool]:
    primary = recipes.primary()
    adapter = get_adapter(primary.ecosystem)
    sub = recipes.sub_project_path

    with OptimizationWorkspace(repo_path) as ws:
        if candidate.file_patches:
            for rel, content in candidate.file_patches.items():
                ok, _ = apply_file_content(ws.root, rel, content)
                if not ok:
                    return False, False
        elif candidate.diff:
            ok, _ = apply_unified_diff(ws.root, candidate.diff)
            if not ok:
                return False, False
        else:
            return False, False

        cwd = ws.cwd(sub)
        install = adapter.run_install(primary, cwd)
        if not install.ok:
            return False, False
        full = adapter.run_full_tests(primary, cwd)
        tests_ok = full.ok
        equiv_ok = True
        if testing.output_hashes:
            h = _stdout_hash(full.stdout)
            expected = testing.output_hashes.get("test_suite")
            if expected is not None and expected != h:
                equiv_ok = False
        return tests_ok, equiv_ok


def run_correctness_batch(
    item: HotspotPlanItem,
    batch: CandidateBatch,
    repo_path: Path,
    recipes: StageRecipes,
    testing: TestingReport,
) -> dict[str, tuple[bool, bool]]:
    out: dict[str, tuple[bool, bool]] = {}
    for i, cand in enumerate(batch.candidates):
        tests_ok, equiv_ok = run_correctness_for_candidate(cand, repo_path, recipes, testing)
        out[cand.id] = (tests_ok, equiv_ok)
        batch.candidates[i] = cand.model_copy(
            update={"tests_passed": tests_ok, "equivalence_ok": equiv_ok}
        )
    return out