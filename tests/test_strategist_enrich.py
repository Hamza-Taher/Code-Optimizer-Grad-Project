"""Tests for Test strategist Phase 4, using a fake LLM."""
import json

from test_strategist.enrich import enrich_plan
from test_strategist.models import PlanDraft, PlanItem, ScoredResult

GOOD = json.dumps({"key_scenarios": ["empty input"], "dependency_plan": "none"})
DRAFT = PlanDraft(root="x", items=[PlanItem(target="a.py::f", file="a.py")])
SCORED = ScoredResult(root="x")


def run(llm):
    return enrich_plan(DRAFT, SCORED, llm)


def test_good_answer_is_used():
    item = run(lambda p: GOOD).items[0]
    assert item.enriched and item.key_scenarios == ["empty input"]


def test_retries_once():
    answers = iter(["not json", GOOD])
    assert run(lambda p: next(answers)).items[0].enriched


def test_bad_answers_keep_the_draft_item():
    plan = run(lambda p: "not json")
    assert not plan.items[0].enriched and plan.items[0].target == "a.py::f"
    assert any("LLM failed" in w for w in plan.warnings)


def test_api_error_does_not_crash():
    def broken(prompt):
        raise RuntimeError("no network")
    assert not run(broken).items[0].enriched


def test_empty_scenarios_are_rejected():
    empty = json.dumps({"key_scenarios": [], "dependency_plan": ""})
    assert not run(lambda p: empty).items[0].enriched