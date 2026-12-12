"""O2-B apply patches and run smoke tests in an isolated workspace."""

from __future__ import annotations

from pathlib import Path

from optimization.models import PatchCandidate
from optimization.patch_apply import apply_file_content, apply_unified_diff
from optimization.recipes import StageRecipes
from optimization.sandbox.adapters.registry import get_adapter
from optimization.workspace import OptimizationWorkspace


def evaluate_candidate(
    candidate: PatchCandidate,
    repo_path: Path,
    recipes: StageRecipes,
) -> PatchCandidate:
    primary = recipes.primary()
    adapter = get_adapter(primary.ecosystem)
    cwd_rel = recipes.sub_project_path

    with OptimizationWorkspace(repo_path) as ws:
        workspace_root = ws.cwd(cwd_rel)
        if candidate.file_patches:
            for rel, content in candidate.file_patches.items():
                ok, msg = apply_file_content(ws.root, rel, content)
                if not ok:
                    return candidate.model_copy(update={"build_ok": False, "smoke_tests_ok": False, "rationale": msg})
        elif candidate.diff:
            ok, msg = apply_unified_diff(ws.cwd(), candidate.diff)
            if not ok:
                return candidate.model_copy(update={"build_ok": False, "smoke_tests_ok": False, "rationale": msg})
        else:
            return candidate.model_copy(update={"build_ok": False, "smoke_tests_ok": False, "rationale": "no diff"})

        install = adapter.run_install(primary, workspace_root)
        if not install.ok:
            return candidate.model_copy(
                update={"build_ok": False, "smoke_tests_ok": False, "rationale": install.stderr or "install failed"}
            )
        smoke = adapter.run_smoke_tests(primary, workspace_root)
        return candidate.model_copy(
            update={
                "build_ok": True,
                "smoke_tests_ok": smoke.ok,
                "rationale": candidate.rationale if smoke.ok else (smoke.stderr or "smoke failed"),
            }
        )