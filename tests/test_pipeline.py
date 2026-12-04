"""Integration tests for phases 1-6. Phase 5 is faked, so no Docker is needed."""
import json
import pytest
from repo_analyzer import __main__ as cli
from repo_analyzer.phase5_sandbox import SandboxResult, VerifiedRecipe


@pytest.fixture
def sample_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "requirements.txt").write_text("requests\n")
    (repo / "app.py").write_text("def add(a, b):\n    return a + b\nx = eval('1')\n")
    (repo / "tests" / "test_app.py").write_text("def test_a():\n    assert True\n")
    return repo


@pytest.fixture(autouse=True)
def fake_docker(monkeypatch):
    """No Docker needed: phase 5 is replaced by a fake that 'verifies' every recipe."""
    monkeypatch.setattr(cli, "docker_available", lambda: True)

    def fake_verify(discovery, recipes, **_):
        results = [
            VerifiedRecipe(r.sub_project, r, "verified" if r.test_commands else "partial",
                           "high" if r.test_commands else "medium",
                           2 if r.test_commands else 0, 1)
            for r in recipes.recipes
        ]
        return SandboxResult(discovery.root, discovery.fingerprint, results)

    monkeypatch.setattr(cli, "verify_recipes", fake_verify)


def run(repo, tmp_path, *flags):
    return cli.main([str(repo), *flags,
                     "--profile-out", str(tmp_path / "out" / "profile.json"),
                     "--llm-view-out", str(tmp_path / "out" / "llm.json")])


def test_all_phases_produce_profile_and_llm_view(sample_repo, tmp_path):
    assert run(sample_repo, tmp_path, "--all") == cli.EXIT_OK
    profile = json.loads((tmp_path / "out" / "profile.json").read_text())
    assert profile["handoff"]["ready"] is True
    assert profile["sub_projects"][0]["static"]["risk_counts"] == {"Dangerous Execution": 1}


def test_llm_view_contains_no_repository_text(sample_repo, tmp_path):
    run(sample_repo, tmp_path, "--all")
    text = (tmp_path / "out" / "llm.json").read_text()
    for leaked in ("app.py", "test_app", str(sample_repo)):  # allowlisted commands may name requirements.txt
        assert leaked not in text


def test_profile_without_sandbox_never_reaches_high(sample_repo, tmp_path):
    run(sample_repo, tmp_path, "--profile")
    profile = json.loads((tmp_path / "out" / "profile.json").read_text())
    assert profile["sub_projects"][0]["confidence"] != "high"
    assert profile["handoff"]["ready"] is False


def test_strict_returns_1_when_nothing_verified(sample_repo, tmp_path):
    assert run(sample_repo, tmp_path, "--profile", "--strict") == cli.EXIT_NOT_READY


def test_phase5_crash_does_not_stop_phase6(sample_repo, tmp_path, monkeypatch):
    def boom(**_):
        raise RuntimeError("docker down")
    monkeypatch.setattr(cli, "verify_recipes", boom)
    assert run(sample_repo, tmp_path, "--all") == cli.EXIT_OK
    assert (tmp_path / "out" / "profile.json").exists()


def test_missing_repo_and_missing_docker(tmp_path, sample_repo, monkeypatch):
    assert cli.main([str(tmp_path / "nope")]) == cli.EXIT_USAGE
    monkeypatch.setattr(cli, "docker_available", lambda: False)
    assert cli.main([str(sample_repo), "--verify-recipes"]) == cli.EXIT_USAGE


def test_same_input_gives_same_profile(sample_repo, tmp_path):
    run(sample_repo, tmp_path, "--all")
    first = (tmp_path / "out" / "profile.json").read_text()
    run(sample_repo, tmp_path, "--all")
    assert first == (tmp_path / "out" / "profile.json").read_text()
