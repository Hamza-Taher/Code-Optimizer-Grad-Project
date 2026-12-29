"""context.py - Test Writer Phase 1: turn test_plan.json into context.json.

For every planned target it collects what the LLM may see: the function's source, signature and
docstring, up to 3 places that call it, the existing tests that touch it, the fixtures that are
available, and 3 existing tests as style examples. It also detects the project's test framework.

Everything here is deterministic (no LLM) and name-based, like the Strategist's call graph, so
matches are approximate: a name shared by many functions can give a few wrong hints.

    py -m test_writer.context --plan results\\boltons\\test_plan.json
    py -m test_writer.context --plan results\\boltons\\test_plan.json --root ..\\boltons --out results\\boltons\\context.json
"""
from __future__ import annotations

import argparse
import ast
import os
import textwrap
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from test_strategist import phase1_signals
from test_strategist.callees import signature_of
from test_strategist.extract import extract_functions
from test_strategist.models import StrategyPlan
from test_strategist.signals import called_names

from .kinds import plan_tasks
from .models import (ContextFile, ContextPack, ExistingTest, FixtureInfo, FrameworkInfo,
                     UsageExample)

MAX_USAGE_EXAMPLES = 3
MAX_STYLE_EXAMPLES = 3
MAX_EXISTING_TESTS = 5
MAX_FIXTURES = 12
MAX_SNIPPET_LINES = 15        # lines kept from a caller's source
MAX_TEST_CHARS = 1500         # characters kept from one existing test

_SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", ".pytest_cache", ".mypy_cache", ".tox", ".nox",
              "venv", ".venv", "env", "node_modules", "site-packages", "build", "dist", ".eggs"}


# ---------------------------------------------------------------------------
# reading the project's tests
# ---------------------------------------------------------------------------
def _is_test_file(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test.py")


def find_test_files(root: Path) -> list[str]:
    """Relative posix paths of test files and conftest.py files (pruned walk, deterministic)."""
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.endswith(".egg-info"))
        for name in sorted(filenames):
            if name.endswith(".py") and (_is_test_file(name) or name == "conftest.py"):
                found.append((Path(dirpath) / name).relative_to(root).as_posix())
    return found


@dataclass
class _TestFunc:
    file: str
    name: str
    class_name: str | None
    source: str
    calls: set[str]
    file_text: str


@dataclass
class _TestIndex:
    tests: list[_TestFunc] = field(default_factory=list)
    fixtures: list[FixtureInfo] = field(default_factory=list)
    texts: dict[str, str] = field(default_factory=dict)       # file -> source text
    unittest_classes: int = 0
    warnings: list[str] = field(default_factory=list)


def _fixture_scope(node) -> str | None:
    """'function' / 'session' ... if the function is a pytest fixture, else None."""
    for dec in node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = target.id if isinstance(target, ast.Name) else getattr(target, "attr", "")
        if name == "fixture":
            if isinstance(dec, ast.Call):
                for kw in dec.keywords:
                    if kw.arg == "scope" and isinstance(kw.value, ast.Constant):
                        return str(kw.value.value)
            return "function"
    return None


def _node_source(lines: list[str], node) -> str:
    start = min([node.lineno] + [d.lineno for d in node.decorator_list])
    return textwrap.dedent("\n".join(lines[start - 1:node.end_lineno]))


def _is_unittest_class(node: ast.ClassDef) -> bool:
    for base in node.bases:
        name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
        if name == "TestCase":
            return True
    return False


def index_tests(root: Path, test_files: list[str]) -> _TestIndex:
    index = _TestIndex()
    for rel in test_files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text, filename=rel)
        except (OSError, SyntaxError) as exc:
            index.warnings.append(f"Could not parse test file {rel}: {exc}")
            continue
        index.texts[rel] = text
        lines = text.splitlines()

        def visit(body, class_name=None):
            for node in body:
                if isinstance(node, ast.ClassDef):
                    if _is_unittest_class(node):
                        index.unittest_classes += 1
                    visit(node.body, node.name)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    scope = _fixture_scope(node)
                    if scope is not None:
                        index.fixtures.append(FixtureInfo(name=node.name, file=rel, scope=scope))
                    elif node.name.startswith("test") and not rel.endswith("conftest.py"):
                        src = _node_source(lines, node)
                        index.tests.append(_TestFunc(rel, node.name, class_name, src,
                                                     called_names(src), text))
        visit(tree.body)
    return index


def detect_framework(index: _TestIndex, test_files: list[str]) -> FrameworkInfo:
    test_only = [f for f in test_files if not f.endswith("conftest.py")]
    texts = " ".join(index.texts.values())
    has_pytest = ("import pytest" in texts or "from pytest" in texts or bool(index.fixtures)
                  or any(f.endswith("conftest.py") for f in test_files))
    name = "unittest" if (index.unittest_classes and not has_pytest) else "pytest"

    dirs = [PurePosixPath(f).parts[0] for f in test_only if len(PurePosixPath(f).parts) > 1]
    test_dir = max(set(dirs), key=dirs.count) if dirs else "tests"
    suffix_style = sum(1 for f in test_only if PurePosixPath(f).name.endswith("_test.py"))
    pattern = "*_test.py" if test_only and suffix_style > len(test_only) / 2 else "test_*.py"
    return FrameworkInfo(
        name=name, test_dir=test_dir, file_pattern=pattern,
        uses_fixtures=bool(index.fixtures),
        uses_parametrize="parametrize" in texts,
        uses_mock=any(w in texts for w in ("unittest.mock", "import mock", "mock.patch", "mocker", "monkeypatch")),
    )


# ---------------------------------------------------------------------------
# per-target helpers
# ---------------------------------------------------------------------------
def module_path(file: str) -> str:
    """'pkg/a.py' -> 'pkg.a'; 'src/pkg/__init__.py' -> 'pkg'."""
    parts = list(PurePosixPath(file).with_suffix("").parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _split_target(target: str) -> tuple[str, str, str | None]:
    """'pkg/a.py::Cache.get' -> ('Cache.get', 'get', 'Cache'); a constructor is looked up by class name."""
    qualname = target.split("::", 1)[-1]
    parts = qualname.split(".")
    short = parts[-1]
    class_name = parts[-2] if len(parts) > 1 else None
    if short == "__init__" and class_name:
        short = class_name
    return qualname, short, class_name


def _docstring(source: str) -> str:
    try:
        tree = ast.parse(textwrap.dedent(source))
    except SyntaxError:
        return ""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return ast.get_docstring(node) or ""
    return ""


def _normalize(source: str) -> str:
    """Fix the indentation of a method's source.

    The Strategist stores a method as it was cut from the file: the first line has no indent but the
    body still carries the class indent. Move the body back so it sits 4 spaces under the `def`.
    """
    lines = source.splitlines()
    if len(lines) > 1 and lines[0][:1] not in (" ", "\t"):
        body = [ln for ln in lines[1:] if ln.strip()]
        strip = max(min(len(ln) - len(ln.lstrip(" ")) for ln in body) - 4, 0) if body else 0
        if strip:
            lines = [lines[0]] + [ln[strip:] if not ln[:strip].strip() else ln for ln in lines[1:]]
    return "\n".join(lines)


def _clip(text: str, max_lines: int = MAX_SNIPPET_LINES, max_chars: int = MAX_TEST_CHARS) -> str:
    text = textwrap.dedent(_normalize(text))
    lines = text.splitlines()
    if len(lines) > max_lines:
        text = "\n".join(lines[:max_lines]) + "\n    # ..."
    return text if len(text) <= max_chars else text[:max_chars] + "\n    # ..."


def _existing_tests_for(index: _TestIndex, short: str, class_name: str | None,
                        module: str) -> list[_TestFunc]:
    last = module.split(".")[-1]
    hits = []
    for t in index.tests:
        if short not in t.calls:
            continue
        # a method name alone is too common: the test file must mention the class or the module
        # (tests often import the class under another name, so the module is a second chance)
        if class_name and class_name not in t.file_text and not (last and last in t.file_text):
            continue
        hits.append(t)
    return hits


def _usage_examples_for(item, functions, calls_cache) -> list[UsageExample]:
    _, short, class_name = _split_target(item.target)
    callers = []
    for fn in functions:
        if fn.target == item.target or _is_test_file(Path(fn.file).name):
            continue
        if short not in calls_cache[fn.target]:
            continue
        if class_name and class_name not in fn.source and fn.file != item.file:
            continue
        callers.append(fn)
    callers.sort(key=lambda f: (len(f.source), f.target))      # short, readable examples first
    return [UsageExample(caller=f.target, snippet=_clip(f.source)) for f in callers[:MAX_USAGE_EXAMPLES]]


def _style_examples(touching: list[_TestFunc], index: _TestIndex, module: str) -> list[ExistingTest]:
    last = module.split(".")[-1] if module else ""
    same_module = [t for t in index.tests if last and Path(t.file).stem in (f"test_{last}", f"{last}_test")]
    rest = sorted(index.tests, key=lambda t: (len(t.source), t.file, t.name))
    chosen: list[ExistingTest] = []
    seen: set[tuple[str, str]] = set()
    for t in [*touching, *same_module, *rest]:
        key = (t.file, t.name)
        if key in seen:
            continue
        seen.add(key)
        chosen.append(ExistingTest(file=t.file, name=t.name, source=_clip(t.source, 40)))
        if len(chosen) == MAX_STYLE_EXAMPLES:
            break
    return chosen


def _project_files(root: Path) -> list[str]:
    phase1 = phase1_signals.filter_repo(root)
    discovery = phase1_signals.discover(phase1)
    return [f for sp in discovery.sub_projects for f in sp.files if f.endswith(".py")]


# ---------------------------------------------------------------------------
# the phase
# ---------------------------------------------------------------------------
def build_context(plan: StrategyPlan, root: str | Path | None = None,
                  files: list[str] | None = None) -> ContextFile:
    root = Path(root or plan.root)
    warnings: list[str] = []

    functions, extract_warnings = extract_functions(root, files if files is not None else _project_files(root))
    warnings.extend(extract_warnings)
    by_target = {f.target: f for f in functions}
    calls_cache = {f.target: called_names(f.source) for f in functions}

    test_files = find_test_files(root)
    index = index_tests(root, test_files)
    warnings.extend(index.warnings)
    if not index.tests:
        warnings.append("No existing tests found: style examples and existing tests will be empty.")
    framework = detect_framework(index, test_files)
    conftest_fixtures = [fx for fx in index.fixtures if fx.file.endswith("conftest.py")]

    packs: list[ContextPack] = []
    for item in plan.items:
        found = by_target.get(item.target)
        if not item.source or not item.lineno:
            if found is None:
                warnings.append(f"Skipped {item.target}: not found in the project files (plan is out of date?).")
                continue
            item = item.model_copy(update={"source": found.source, "lineno": found.lineno})

        qualname, short, class_name = _split_target(item.target)
        module = module_path(item.file)
        touching = _existing_tests_for(index, short, class_name, module)
        touched_files = {t.file for t in touching}
        local_fixtures = [fx for fx in index.fixtures if fx.file in touched_files]
        fixtures = {fx.name: fx for fx in [*conftest_fixtures, *local_fixtures]}

        data = {k: v for k, v in item.model_dump().items() if k in ContextPack.model_fields}
        data.update(
            source=_normalize(item.source),
            module=module, qualname=qualname,
            signature=signature_of(item.source) or "",
            docstring=_docstring(item.source),
            tasks=plan_tasks(item),
            usage_examples=_usage_examples_for(item, functions, calls_cache),
            existing_tests=[ExistingTest(file=t.file, name=t.name, source=_clip(t.source, 40))
                            for t in touching[:MAX_EXISTING_TESTS]],
            fixtures=[fixtures[n] for n in sorted(fixtures)][:MAX_FIXTURES],
            style_examples=_style_examples(touching, index, module),
        )
        packs.append(ContextPack(**data))

    return ContextFile(root=str(root), fingerprint=plan.fingerprint, framework=framework,
                       packs=packs, warnings=warnings)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True, help="path to test_plan.json")
    ap.add_argument("--root", default=None, help="repo root (default: the root stored in the plan)")
    ap.add_argument("--out", default=None, help="default: context.json next to the plan")
    a = ap.parse_args(argv)
    plan = StrategyPlan.model_validate_json(Path(a.plan).read_text(encoding="utf-8"))
    ctx = build_context(plan, a.root)
    out = Path(a.out) if a.out else Path(a.plan).with_name("context.json")
    out.write_text(ctx.model_dump_json(indent=2), encoding="utf-8")
    print(f"{len(ctx.packs)} context packs -> {out}")
    for w in ctx.warnings:
        print("warning:", w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())