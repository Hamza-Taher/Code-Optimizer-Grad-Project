"""budget.py - Phase 3: choose which functions fit in the budget."""
from __future__ import annotations
import ast
import textwrap
from pydantic import BaseModel
from .models import PlanDraft, PlanItem, ScoredFunction, ScoredResult
class BudgetConfig(BaseModel):
    """Placeholder numbers: agree on them with the team."""
    max_targets: int = 10
    top_k: int = 30
    max_tokens: int = 20_000
    overhead_tokens: int = 500          # prompt and answer per function
    price_per_1k_tokens: float = 0.0    # set the real price to use max_cost
    max_cost: float | None = None
def estimate_tokens(fn: ScoredFunction, cfg: BudgetConfig) -> int:
    return len(fn.source) // 4 + cfg.overhead_tokens
def test_types(fn: ScoredFunction) -> list[str]:
    types = ["unit"]
    if fn.signals.complexity > 0 or fn.missing_branches:
        types.append("edge")
    if "raise " in fn.source or "except" in fn.source:
        types.append("error")
    if fn.signals.sensitivity >= 0.6:
        types.append("security")
    return types
def mock_strategy(source: str) -> str:
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return "none"
    calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
    needed: list[str] = []
    if any(c.startswith("subprocess.") or c == "os.system" for c in calls):
        needed.append("mock subprocess calls")
    if any(c.startswith(("requests.", "httpx.", "urllib.")) or c == "urlopen" for c in calls):
        needed.append("mock network calls")
    if any(c == "open" or c.endswith(("read_text", "write_text")) for c in calls):
        needed.append("use tmp_path for files")
    if "input" in calls:
        needed.append("monkeypatch input")
    return "; ".join(needed) or "none"
def select_targets(scored: ScoredResult, cfg: BudgetConfig | None = None) -> PlanDraft:
    cfg = cfg or BudgetConfig()
    changed = [f for f in scored.functions if f.signals.changed]
    rest = [f for f in scored.functions if not f.signals.changed]
    pool = sorted(rest, key=lambda f: (-f.risk_score, f.target))[:cfg.top_k]
    pool.sort(key=lambda f: (-f.risk_score / estimate_tokens(f, cfg), f.target))
    # changed functions are always included, even over the limits
    chosen = list(changed)
    used = sum(estimate_tokens(f, cfg) for f in chosen)
    for fn in pool:
        total = used + estimate_tokens(fn, cfg)
        over_cost = cfg.max_cost is not None and total / 1000 * cfg.price_per_1k_tokens > cfg.max_cost
        if len(chosen) >= cfg.max_targets or total > cfg.max_tokens or over_cost:
            continue
        chosen.append(fn)
        used = total
    warnings = list(scored.warnings)
    cost = used / 1000 * cfg.price_per_1k_tokens
    if (len(chosen) > cfg.max_targets or used > cfg.max_tokens
            or (cfg.max_cost is not None and cost > cfg.max_cost)):
        warnings.append("Changed functions alone exceed the budget.")
    if not chosen:
        warnings.append("No functions selected.")
    items = [PlanItem(target=f.target, file=f.file, risk_reasons=f.risk_reasons,
                      test_types=test_types(f), mock_strategy=mock_strategy(f.source),
                      lineno=f.lineno, source=f.source, uncovered=f.signals.uncovered,
                      missing_branches=f.missing_branches, missing_lines=f.missing_lines,
                      callee_signatures=f.callee_signatures)
             for f in chosen]
    return PlanDraft(root=scored.root, fingerprint=scored.fingerprint, items=items, warnings=warnings)
