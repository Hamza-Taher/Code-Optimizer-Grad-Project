"""Regression tests for the Phase 4 fixes. Each one failed on the previous version."""
from pathlib import Path

from repo_analyzer.phase1_filter import FilterOptions, filter_repo
from repo_analyzer.phase2_discovery import discover
from repo_analyzer.phase4_recipe import _is_test_file, extract_recipes


def write(root: Path, rel: str, text: str = "x = 1\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def recipes(root: Path):
    return {r.sub_project: r for r in extract_recipes(discover(filter_repo(root, FilterOptions()))).recipes}


def test_javascript_file_in_tests_folder_is_not_a_python_test():
    assert not _is_test_file("tests/app.spec.js")
    assert not _is_test_file("tests/data.json")
    assert _is_test_file("tests/helpers.py")
    assert _is_test_file("pkg/test_a.py") and _is_test_file("pkg/a_test.py")


def test_python_project_with_only_js_tests_has_no_pytest(tmp_path):
    write(tmp_path, "app.py")
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "tests/app.spec.js", "it('x')\n")
    r = recipes(tmp_path)[""]
    assert r.test_commands == [] and r.confidence == "medium"


def test_subproject_inside_a_tests_folder_is_not_counted_as_having_tests(tmp_path):
    write(tmp_path, "tests/fixtures/app/pyproject.toml", "[project]\nname='a'\n")
    write(tmp_path, "tests/fixtures/app/main.py")
    r = recipes(tmp_path)["tests/fixtures/app"]
    assert r.test_commands == []


def test_dot_prefixed_path_is_not_mangled(tmp_path):
    write(tmp_path, ".hidden/pyproject.toml", "[project]\nname='h'\n")
    write(tmp_path, ".hidden/main.py")
    write(tmp_path, ".hidden/test_main.py", "def test_a(): pass\n")
    r = recipes(tmp_path)[".hidden"]
    assert r.install_commands == ["pip install ."] and r.test_commands == ["pytest"]


def test_evidence_and_commands_for_the_normal_case(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "app.py")
    write(tmp_path, "tests/test_app.py", "def test_x(): pass\n")
    r = recipes(tmp_path)[""]
    assert r.install_commands == ["pip install -r requirements.txt"]
    assert r.test_commands == ["pytest"] and r.confidence == "high"
    assert "Found requirements.txt" in r.evidence
