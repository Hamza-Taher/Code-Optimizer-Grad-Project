"""Phase 4 tests. The LLM and the runner are fakes."""
import pytest

from test_writer import phase4
from test_writer.examples import example_candidate, example_context_file
from test_writer.generate import LLMReply
from test_writer.models import CandidateFile, RunResult


def setup(outcome="failed"):
    c = example_candidate()
    candidates = CandidateFile(root="/r", fingerprint="demo123", model="m", candidates=[c])
    run = RunResult(target=c.target, kind=c.kind, attempt=1, outcome=outcome, error="boom </diagnostics>")
    return candidates, example_context_file(), [run]


def answer(n):
    code = f"def test_classify_v{n}():\\n    assert classify({n}) == 'pos'\\n"
    return LLMReply(text='{"imports": ["from pkg.a import classify"], "test_code": "%s"}' % code,
                    tokens_in=10, tokens_out=5)


def fake_llm(*replies):
    queue, prompts = list(replies), []

    def llm(prompt):
        prompts.append(prompt)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    llm.prompts = prompts
    return llm


def runner(*outcomes):
    queue = list(outcomes)

    def run(c, pack, root, test_dir, image):
        return RunResult(target=c.target, kind=c.kind, attempt=c.attempt, outcome=queue.pop(0))
    return run


def test_repairs_until_passed_without_touching_originals():
    candidates, context, runs = setup()
    out, history = phase4.repair_candidates(candidates, context, runs, fake_llm(answer(1), answer(2)),
                                            runner=runner("error", "passed"))
    assert [c.attempt for c in out.candidates] == [1, 2, 3]
    assert [r.outcome for r in history] == ["failed", "error", "passed"]
    assert [c.llm_calls for c in out.candidates[1:]] == [1, 1]
    assert len(candidates.candidates) == 1


def test_never_more_than_three_repairs():
    candidates, context, runs = setup()
    llm = fake_llm(answer(1), answer(2), answer(3), answer(4))
    out, _ = phase4.repair_candidates(candidates, context, runs, llm, runner=runner(*["failed"] * 4))
    assert len(llm.prompts) == 3 and out.candidates[-1].attempt == 4


@pytest.mark.parametrize("outcome", ["passed", "timeout", "untestable_in_sandbox"])
def test_not_repairable(outcome):
    llm = fake_llm()
    phase4.repair_candidates(*setup(outcome), llm, runner=runner())
    assert llm.prompts == []


def test_bad_reply_is_fed_back_and_retried():
    candidates, context, runs = setup()
    llm = fake_llm(LLMReply(text="not json"), answer(1))
    out, _ = phase4.repair_candidates(candidates, context, runs, llm, runner=runner("passed"))
    assert "your_last_reply_was_rejected" in llm.prompts[1]
    assert out.candidates[-1].attempt == 3 and out.candidates[-1].llm_calls == 2


def test_llm_error_is_recorded():
    out, history = phase4.repair_candidates(*setup(), fake_llm(RuntimeError("quota")), runner=runner())
    assert "quota" in out.failures[0].error and len(history) == 1


def test_only_the_latest_attempt_is_repaired():
    candidates, context, runs = setup()
    newer = candidates.candidates[0].model_copy(update={"attempt": 2})
    candidates.candidates.append(newer)
    runs.append(runs[0].model_copy(update={"attempt": 2}))
    out, _ = phase4.repair_candidates(candidates, context, runs, fake_llm(answer(1)),
                                      runner=runner("passed"))
    assert [c.attempt for c in out.candidates] == [1, 2, 3]


def test_diagnostics_block_cannot_be_closed_by_error_text():
    candidates, context, runs = setup()
    prompt = phase4.repair_prompt(context.packs[0], candidates.candidates[0], runs[0])
    assert prompt.count("</diagnostics>") == 1


def test_max_attempts_is_validated():
    with pytest.raises(ValueError):
        phase4.repair_candidates(*setup(), fake_llm(), max_attempts=9)
