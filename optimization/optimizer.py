"""O2 optimizer: build several candidate versions of one hot function."""

from __future__ import annotations

import ast
import textwrap
import uuid
from typing import Any, Callable

from optimization.code_intelligence import split_symbol_id
from optimization.models import ApproachTag, HotspotPlanItem, PatchCandidate, StaticGateResult
from optimization.patch_apply import diff_hash, make_diff, static_patch_gates
from optimization.stage_config import OptimizationStageConfig
from optimization import syntax
from optimization.transforms.python_transforms import RULES, apply_strategies, iter_functions
from optimization.transforms.syntax_rules import SYNTAX_RULES, apply_syntax_rules

LLMCallback = Callable[[str, dict[str, Any]], "dict[str, Any] | None"]


def _candidate(
    rel: str, old: str, new: str, strategy: ApproachTag, rationale: str, assumptions: list[str]
) -> PatchCandidate:
    diff = make_diff(rel, old, new)
    passed, reasons = static_patch_gates(diff)
    return PatchCandidate(
        id=f"cand_{uuid.uuid4().hex[:10]}",
        strategy_tag=strategy,
        diff=diff,
        diff_hash=diff_hash(diff),
        files_touched=[rel],
        file_patches={rel: new},
        static_gates=StaticGateResult(passed=passed, reasons=reasons),
        rationale=rationale,
        assumptions=assumptions,
    )


def replace_function(source: str, qualname: str, new_code: str) -> str | None:
    """Swap one function's text for `new_code`; None unless it is exactly that function."""
    new_code = textwrap.dedent(new_code).strip("\r\n")
    try:
        target = [n for q, n in iter_functions(ast.parse(source)) if q == qualname]
        parsed = ast.parse(new_code).body
    except (SyntaxError, ValueError):
        return None
    if len(target) != 1 or len(parsed) != 1 or type(parsed[0]) is not type(target[0]):
        return None
    if parsed[0].name != target[0].name or ast.dump(parsed[0].args) != ast.dump(target[0].args):
        return None
    if [ast.dump(d) for d in parsed[0].decorator_list] != [ast.dump(d) for d in target[0].decorator_list]:
        return None
    lines = source.split("\n")
    first = min([target[0].lineno, *(d.lineno for d in target[0].decorator_list)]) - 1
    indent = lines[first][: len(lines[first]) - len(lines[first].lstrip())]
    eol = "\r" if lines[first].endswith("\r") else ""
    body = [(indent + line if line.strip() else "") + eol for line in new_code.splitlines()]
    updated = "\n".join([*lines[:first], *body, *lines[target[0].end_lineno:]])
    try:
        ast.parse(updated)
    except SyntaxError:
        return None
    return updated


def generate_candidates(
    item: HotspotPlanItem,
    source: str,
    config: OptimizationStageConfig | None = None,
    *,
    llm_callback: LLMCallback | None = None,
) -> list[PatchCandidate]:
    """Distinct candidates for the item's function: model ideas, all rules together, each rule alone."""
    config = config or OptimizationStageConfig()
    rel, qualname = split_symbol_id(item.symbol_id)
    found: list[PatchCandidate] = []
    python = rel.endswith(".py")
    rules = list(RULES if python else SYNTAX_RULES)

    if llm_callback is not None:
        if python:
            tree = ast.parse(source)
            code = next((ast.get_source_segment(source, n) for q, n in iter_functions(tree) if q == qualname), "")
        else:
            file = syntax.SourceFile(rel, source)
            code = file.text(file.functions[qualname].node)
        payload = {
            "language": rel.rpartition(".")[2], "function": qualname, "code": code, "hypothesis": item.hypothesis,
            "max_versions": max(config.default_n_candidates // 2, 1),
        }
        reply = llm_callback("optimize_function", payload) or {}
        versions = reply.get("versions")
        for version in versions if isinstance(versions, list) else []:
            if not isinstance(version, str):
                continue
            new = replace_function(source, qualname, version) if python else syntax.replace_function(
                rel, source, qualname, version)
            if new is not None and new != source:
                found.append(_candidate(rel, source, new, "algo_replace", "rewritten by the language model", []))

    for strategies in [rules, *([s] for s in rules)]:
        result = apply_strategies(source, qualname, strategies) if python else apply_syntax_rules(
            rel, source, qualname, strategies)
        if result is not None:
            tag = strategies[0] if len(strategies) == 1 else "algo_replace"
            found.append(_candidate(rel, source, result.source, tag, "; ".join(result.notes), result.assumptions))

    # Equal versions keep the first one's place and the last one's tag, which names the single rule.
    unique = {c.diff_hash: c for c in found if c.static_gates.passed}
    return list(unique.values())[: config.default_n_candidates]
