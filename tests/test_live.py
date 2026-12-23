"""The weekly check on the live models."""

import pytest

from filings import cli
from filings.answer import AnswerResult, ClaimView, QuoteView


@pytest.fixture
def replies(conn, monkeypatch):
    """Answer every weekly question well, except those a test changes."""
    quote = QuoteView.model_construct(text="Supply is tight.", label="NVIDIA", section_title="1A")
    claim = ClaimView.model_construct(text="Supply is tight.", quotes=[quote], facts=[])
    good = {"status": "answered", "claims": [claim]}
    held = {question: dict(good) for question in cli.LIVE_QUESTIONS}
    seen = []

    def answer(_conn, _gateway, question, **options):
        seen.append((question, options))
        return AnswerResult.model_construct(question=question, **held[question])

    monkeypatch.setattr(cli, "answer", answer)
    return held, seen


def test_the_weekly_check_passes_when_every_question_is_answered(replies, capsys):
    _, seen = replies
    assert cli.main(["live"]) == 0
    assert "All three were answered." in capsys.readouterr().out
    # A saved answer would pass even with every model down.
    assert seen == [(q, {"use_cache": False}) for q in cli.LIVE_QUESTIONS]


@pytest.mark.parametrize(("reply", "says"), [
    ({"status": "declined", "message": "Not found."}, "No answer: declined. Not found."),
    ({"status": "needs_company"}, "No answer: needs_company."),
    ({"status": "changes"}, "No answer: changes."),
    ({"status": "quota"}, "No answer: quota."),
    ({"status": "unavailable"}, "No answer: unavailable."),
    ({"status": "answered", "claims": []}, "The answer is empty, or has no quotes."),
])  # fmt: skip
def test_the_weekly_check_fails_on_anything_else_and_still_asks_the_rest(
    replies, capsys, reply, says
):
    held, seen = replies
    held[cli.LIVE_QUESTIONS[0]] = reply
    assert cli.main(["live"]) == 1
    assert f"Failed:\n{cli.LIVE_QUESTIONS[0]} {says}\n" in capsys.readouterr().out
    assert len(seen) == 3


def test_the_weekly_questions_are_not_locked_release_questions():
    locked = (cli.Path("evals") / "heldout-v2.jsonl").read_text(encoding="utf-8")
    assert not [q for q in cli.LIVE_QUESTIONS if q in locked]
