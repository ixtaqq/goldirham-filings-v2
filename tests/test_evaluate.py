"""The questions themselves, scoring answers, and runs that stop and resume."""

import re
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from filings import cli
from filings import evaluate as ev
from filings.answer import answer
from filings.resolve import resolve
from filings.search import load_filings

EVALS = Path(__file__).parent.parent / "evals"

FIGURE = "What was NVIDIA's revenue for the quarter ended July 26, 2026?"
CHANGED = "What changed in Microsoft's risk factors since last year?"
QUARTER = ev.GoldFact(ticker="NVDA", value="96221000000", period_end="2026-07-26",
                      length="quarter")  # fmt: skip


def question(name, text, **more):
    return ev.Question(id=name, type=more.pop("type", "figure"), question=text, **more)


def sources(asked):
    return {g.accession for g in asked.gold_spans}


def test_the_dated_questions_change_only_the_wording():
    old, new = (ev.load_questions(EVALS / f"dev-{v}.jsonl") for v in ("v1", "v2"))
    assert [q.model_copy(update={"question": ""}) for q in old] == [
        q.model_copy(update={"question": ""}) for q in new
    ]
    changed = [b.id for a, b in zip(old, new, strict=True) if a.question != b.question]
    # 18 said "latest". The last one asked for a quarter that has since been filed.
    assert len(changed) == 19
    assert changed[-1] == "unanswerable-008"
    moving = re.compile(r"\b(?:most recent|latest|newest)\b", re.I)
    assert [q.id for q in new if moving.search(q.question)] == []


def test_a_newer_filing_does_not_move_a_dated_question(conn):
    """Four companies filed again after v1's questions were written, which broke nine of them."""
    held = load_filings(conn)
    later = [
        replace(f, accession=f"later-{f.accession}", period_end=f.period_end + timedelta(days=364),
                fiscal_year=(f.fiscal_year or f.period_end.year) + 1)
        for f in held
    ]  # fmt: skip
    filings = sorted([*held, *later], key=lambda f: f.period_end, reverse=True)
    known = {f.accession for f in held}
    asked = [q for q in ev.load_questions(EVALS / "dev-v2.jsonl") if sources(q) <= known]
    assert len([q for q in asked if q.gold_spans]) >= 39
    assert [q.id for q in asked if not sources(q) <= set(resolve(q.question, filings).accessions)
            ] == []  # fmt: skip


def test_a_question_that_searches_the_wrong_filing_is_named(conn):
    text = "What does NVIDIA say about supply in its latest 10-K?"
    row = conn.execute(
        "SELECT s.item, left(s.text, 80) FROM sections s WHERE accession = %s LIMIT 1",
        ("0001045810-26-000075",),
    ).fetchone()
    span = ev.GoldSpan(accession="0001045810-26-000075", section=row[0], quote=row[1])
    asked = question("q", text, type="lookup", gold_spans=[span])
    dated = asked.model_copy(update={
        "question": "What does NVIDIA say about supply in its 10-Q for the quarter ended"
                    " July 26, 2026?"
    })  # fmt: skip
    find = ev.finder(conn)
    assert [r.wrong_filing for r in ev.score_retrieval(conn, [asked, dated], find)[1]] == [
        True, False,
    ]  # fmt: skip


def test_measuring_by_words_never_asks_a_model(conn, monkeypatch, capsys):
    def refuse(*_):
        raise AssertionError("a model was asked")

    monkeypatch.setattr(cli, "QueryEmbedder", refuse)
    assert cli.main(["eval", "retrieval", "--words"]) == 0
    assert "11 filings, by words only" in capsys.readouterr().out


def test_a_run_stops_without_a_model_and_resumes_without_asking_twice(conn, make_gateway, tmp_path):
    asked = [question("figure-1", FIGURE), question("comparison-1", CHANGED, type="comparison")]
    path, said = tmp_path / "run.jsonl", []
    for _ in range(2):
        gateway = make_gateway(free_requests_per_day=0)
        assert not ev.run_answers(conn, gateway, asked, path, None, said.append)
    # A comparison that no model summarized isn't saved as an answer.
    assert [row.id for row in ev.load_run(path)] == ["figure-1"]
    assert [line.split(":")[0] for line in said] == [
        "figure-1", "Stopped at comparison-1", "Stopped at comparison-1",
    ]  # fmt: skip


def test_a_rejected_comparison_counts_against_the_score(conn, make_gateway, provider, tmp_path):
    unproved = {"text": "Both filings describe the same risks.", "fact_ids": [], "evidence": []}
    reply = {"action": "answer", "requests": [], "claims": [unproved], "not_found": []}
    provider.replies = [reply, reply]
    asked, path = [question("comparison-1", CHANGED, type="comparison")], tmp_path / "run.jsonl"
    assert ev.run_answers(conn, make_gateway(), asked, path, None, lambda _: None)
    rows = ev.load_run(path)
    assert [row.result.status for row in rows] == ["changes"]
    score = ev.score_answers(conn, rows, asked)
    assert (score.wrongly_declined.hits, score.both_sides.hits, score.chat_calls) == (1, 0, 2)


def test_a_figure_for_the_wrong_period_or_length_is_reported(conn, make_gateway):
    result = answer(conn, make_gateway(), FIGURE)
    row = ev.RunRow(id="q", type="figure", answerable=True, result=result, raw_replies=[])

    def wrong(**change):
        fact = QUARTER.model_copy(update=change)
        return ev.score_answers(conn, [row], [question("q", FIGURE, gold_facts=[fact])])

    assert wrong().wrong_figures == []
    assert wrong().figures_checked == 1
    assert wrong(period_end="2026-04-26").wrong_figures == ["q"]
    assert wrong(length="half").wrong_figures == ["q"]
    assert wrong(value="96222000000").wrong_figures == ["q"]


def test_extra_facts_in_the_expected_answer_are_never_required(conn, make_gateway):
    result = answer(conn, make_gateway(), FIGURE)
    row = ev.RunRow(id="q", type="figure", answerable=True, result=result, raw_replies=[])
    asked = question("q", FIGURE, gold_facts=[QUARTER], gold_answer="The figure.")
    more = asked.model_copy(update={"gold_answer": "The figure. The six-month one was $1 million."})
    assert ev.score_answers(conn, [row], [asked]) == ev.score_answers(conn, [row], [more])
