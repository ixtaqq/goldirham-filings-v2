"""Scoring answers, and runs that stop and resume."""

from filings import evaluate as ev
from filings.answer import answer

FIGURE = "What was NVIDIA's revenue for the quarter ended July 26, 2026?"
CHANGED = "What changed in Microsoft's risk factors since last year?"
QUARTER = ev.GoldFact(ticker="NVDA", value="96221000000", period_end="2026-07-26",
                      length="quarter")  # fmt: skip


def question(name, text, **more):
    return ev.Question(id=name, type=more.pop("type", "figure"), question=text, **more)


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
