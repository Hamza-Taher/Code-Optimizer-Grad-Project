"""Tests for Test Writer Phase 1 (context pack)."""
import json
import textwrap

import pytest

from test_strategist.models import EnrichedItem, StrategyPlan
from test_writer import context as ctx
from test_writer.context import (build_context, detect_framework, find_test_files, index_tests,
                                 main, module_path)
from test_writer.models import ContextFile

A_PY = '''\
def classify(n):
    """Label a number."""
    if n < 0:
        return "neg"
    if n == 0:
        return "zero"
    return "pos"


def report(values):
    return [classify(v) for v in values]


def other(values):
    return [classify(v) for v in values] + [classify(0), classify(1)]


class Cache:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)
'''

TEST_A = '''\
import pytest
from pkg.a import classify, Cache


def test_classify_negative():
    assert classify(-1) == "neg"


@pytest.mark.parametrize("n", [1, 2])
def test_classify_positive(n, tmp_path):
    assert classify(n) == "pos"


class TestCache:
    def test_get_missing(self):
        assert Cache().get("x") is None


def test_unrelated():
    assert 1 + 1 == 2
'''

CONFTEST = '''\
import pytest


@pytest.fixture(scope="session")
def data():
    return {}


@pytest.fixture
def client():
    return object()
'''


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "a.py").write_text(A_PY)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "conftest.py").write_text(CONFTEST)
    (tmp_path / "tests" / "test_a.py").write_text(TEST_A)
    return tmp_path


def item(target, **kw):
    return EnrichedItem(target=target, file=target.split("::")[0], **kw)


def plan_for(repo, *targets, **kw):
    return StrategyPlan(root=str(repo), fingerprint="fp", items=[item(t, **kw) for t in targets])


FILES = ["pkg/a.py", "pkg/__init__.py"]


# ---------------------------------------------------------------- small helpers
@pytest.mark.parametrize("file,expected", [
    ("pkg/a.py", "pkg.a"), ("pkg/__init__.py", "pkg"), ("src/pkg/a.py", "pkg.a"), ("top.py", "top"),
])
def test_module_path(file, expected):
    assert ctx.module_path(file) == expected


def test_normalize_fixes_method_indentation():
    cut = "def get(self, k):\n        x = 1\n        return x"
    assert ctx._normalize(cut) == "def get(self, k):\n    x = 1\n    return x"
    assert ctx._normalize("def f():\n    return 1") == "def f():\n    return 1"


def test_split_target():
    assert ctx._split_target("a.py::f") == ("f", "f", None)
    assert ctx._split_target("a.py::Cache.get") == ("Cache.get", "get", "Cache")
    assert ctx._split_target("a.py::Cache.__init__") == ("Cache.__init__", "Cache", "Cache")


# ---------------------------------------------------------------- reading tests
def test_find_test_files_skips_junk(repo):
    (repo / ".venv").mkdir()
    (repo / ".venv" / "test_junk.py").write_text("def test_x(): pass")
    assert find_test_files(repo) == ["tests/conftest.py", "tests/test_a.py"]


def test_index_finds_tests_fixtures_and_methods(repo):
    index = index_tests(repo, find_test_files(repo))
    assert {t.name for t in index.tests} == {"test_classify_negative", "test_classify_positive",
                                             "test_get_missing", "test_unrelated"}
    assert {(f.name, f.scope) for f in index.fixtures} == {("data", "session"), ("client", "function")}
    method = next(t for t in index.tests if t.name == "test_get_missing")
    assert method.class_name == "TestCache" and method.source.startswith("def test_get_missing")
    parametrized = next(t for t in index.tests if t.name == "test_classify_positive")
    assert parametrized.source.startswith("@pytest.mark.parametrize")      # decorators are kept


def test_unparsable_test_file_gives_warning_not_crash(repo):
    (repo / "tests" / "test_bad.py").write_text("def broken(:")
    index = index_tests(repo, find_test_files(repo))
    assert any("test_bad.py" in w for w in index.warnings)


def test_detect_pytest_style(repo):
    files = find_test_files(repo)
    fw = detect_framework(index_tests(repo, files), files)
    assert (fw.name, fw.test_dir, fw.file_pattern) == ("pytest", "tests", "test_*.py")
    assert fw.uses_fixtures and fw.uses_parametrize and not fw.uses_mock


def test_detect_unittest_and_mock(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "check_a_test.py").write_text(textwrap.dedent('''\
        import unittest
        from unittest import mock

        class T(unittest.TestCase):
            def test_x(self):
                with mock.patch("os.getcwd"):
                    self.assertTrue(True)
        '''))
    files = find_test_files(tmp_path)
    fw = detect_framework(index_tests(tmp_path, files), files)
    assert fw.name == "unittest" and fw.file_pattern == "*_test.py" and fw.uses_mock


# ---------------------------------------------------------------- build_context
def test_pack_has_signature_docstring_module_and_tasks(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES).packs[0]
    assert pack.signature == "def classify(n)" and pack.docstring == "Label a number."
    assert pack.module == "pkg.a" and pack.qualname == "classify" and pack.lineno == 1
    assert [t.kind for t in pack.tasks] == ["characterization", "property"]


def test_existing_tests_match_by_name(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES).packs[0]
    assert {t.name for t in pack.existing_tests} == {"test_classify_negative", "test_classify_positive"}


def test_method_tests_need_the_class_or_module_in_the_test_file(repo):
    (repo / "tests" / "test_other.py").write_text("def test_get_elsewhere(d):\n    d.get('k')\n")
    pack = build_context(plan_for(repo, "pkg/a.py::Cache.get"), files=FILES).packs[0]
    assert [t.name for t in pack.existing_tests] == ["test_get_missing"]


def test_constructor_is_found_by_class_name(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::Cache.__init__"), files=FILES).packs[0]
    assert [t.name for t in pack.existing_tests] == ["test_get_missing"]


def test_usage_examples_are_other_callers_shortest_first(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES).packs[0]
    assert [u.caller for u in pack.usage_examples] == ["pkg/a.py::report", "pkg/a.py::other"]
    assert pack.usage_examples[0].snippet.startswith("def report(values):")


def test_usage_examples_are_capped_and_clipped(repo):
    body = "\n".join(f"    x{i} = classify({i})" for i in range(40))
    (repo / "pkg" / "b.py").write_text("".join(f"def c{i}(): \n{body}\n\n" for i in range(5)))
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES + ["pkg/b.py"]).packs[0]
    assert len(pack.usage_examples) == 3
    assert all(len(u.snippet.splitlines()) <= 16 for u in pack.usage_examples)


def test_fixtures_come_from_conftest(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES).packs[0]
    assert [f.name for f in pack.fixtures] == ["client", "data"]


def test_style_examples_prefer_tests_that_touch_the_target(repo):
    pack = build_context(plan_for(repo, "pkg/a.py::classify"), files=FILES).packs[0]
    names = [t.name for t in pack.style_examples]
    assert names[:2] == ["test_classify_negative", "test_classify_positive"] and len(names) == 3


def test_plan_fields_are_copied_and_missing_source_is_filled(repo):
    plan = plan_for(repo, "pkg/a.py::classify", missing_lines=[5, 6], missing_branches=["line 3 -> 5"],
                    test_types=["edge"], key_scenarios=["zero"], uncovered=0.5)
    pack = build_context(plan, files=FILES).packs[0]
    assert pack.source.startswith("def classify") and pack.lineno == 1     # plan had no source
    assert pack.missing_lines == [5, 6] and pack.key_scenarios == ["zero"] and pack.uncovered == 0.5
    assert "line 3 -> 5" in " ".join(pack.tasks[0].instructions)


def test_unknown_target_is_skipped_with_a_warning(repo):
    out = build_context(plan_for(repo, "pkg/a.py::classify", "pkg/a.py::ghost"), files=FILES)
    assert len(out.packs) == 1 and any("ghost" in w for w in out.warnings)


def test_repo_without_tests_still_works(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text(A_PY)
    out = build_context(plan_for(tmp_path, "pkg/a.py::classify"), files=["pkg/a.py"])
    pack = out.packs[0]
    assert pack.existing_tests == [] and pack.style_examples == [] and pack.fixtures == []
    assert any("No existing tests" in w for w in out.warnings)
    assert out.framework.name == "pytest"


def test_output_is_valid_deterministic_and_keeps_fingerprint(repo):
    plan = plan_for(repo, "pkg/a.py::classify", "pkg/a.py::Cache.get")
    first = build_context(plan, files=FILES)
    again = build_context(plan, files=FILES)
    assert first.model_dump_json() == again.model_dump_json()
    assert first.fingerprint == "fp"
    assert ContextFile.model_validate_json(first.model_dump_json()) == first


def test_default_file_discovery_uses_the_strategist_discovery(repo, monkeypatch):
    import types
    monkeypatch.setattr(ctx.phase1_signals, "filter_repo", lambda r: types.SimpleNamespace(root=str(r)))
    monkeypatch.setattr(ctx.phase1_signals, "discover",
                        lambda p: types.SimpleNamespace(sub_projects=[types.SimpleNamespace(files=FILES)]))
    assert len(build_context(plan_for(repo, "pkg/a.py::classify")).packs) == 1


def test_cli_writes_context_json_next_to_the_plan(repo, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ctx, "_project_files", lambda root: FILES)
    plan_path = tmp_path / "test_plan.json"
    plan_path.write_text(plan_for(repo, "pkg/a.py::classify").model_dump_json())
    assert main(["--plan", str(plan_path)]) == 0
    data = json.loads((tmp_path / "context.json").read_text())
    assert data["packs"][0]["target"] == "pkg/a.py::classify"
    assert "1 context packs" in capsys.readouterr().out