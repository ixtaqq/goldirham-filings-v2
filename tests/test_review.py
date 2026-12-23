"""The release questions, the lock on them, and the page where the owner checks them."""

import http.client
import json
import threading
from collections import Counter
from pathlib import Path

import pytest

from filings import cli, review
from filings import evaluate as ev
from filings.errors import BadRequest, NotFound

RELEASE = Path("evals/heldout-v2.jsonl")
QUOTE = "Data Center revenue was $89.0 billion, up 117% from a year ago"
SPAN = ev.GoldSpan(accession="0001045810-26-000075", section="I-2", quote=QUOTE)
FACT = ev.GoldFact(ticker="NVDA", value="96221000000", period_end="2026-07-26",
                   length="quarter")  # fmt: skip


@pytest.fixture
def questions(tmp_path):
    path = tmp_path / "heldout-test.jsonl"
    rows = [
        {"id": "a", "type": "lookup", "question": "How large was Data Center revenue?",
         "gold_spans": [SPAN.model_dump()], "gold_answer": "</script><b>", "notes": "kept"},
        {"id": "b", "type": "figure", "question": "What was revenue?",
         "gold_facts": [FACT.model_dump()],
         "figure": {"accession": SPAN.accession, "name": "revenue"}},
    ]  # fmt: skip
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_the_release_set_is_what_the_plan_asks_for():
    asked = ev.load_questions(RELEASE)
    assert Counter(q.type for q in asked) == {
        "figure": 16, "lookup": 10, "risk": 8, "comparison": 10, "cross-company": 6,
        "unanswerable": 10,
    }  # fmt: skip
    assert len({q.id for q in asked}) == len({q.question for q in asked}) == 60
    for q in asked:
        assert q.answerable == bool(q.gold_spans or q.gold_facts) == (q.type != "unanswerable")
        assert bool(q.gold_facts) == (q.type == "figure")
        if q.type in ("comparison", "cross-company"):
            assert len({s.accession for s in q.gold_spans}) >= 2
    notes = [r["notes"] for r in review.read(RELEASE) if r["type"] == "unanswerable"]
    assert sum(n.startswith("Never filed") for n in notes) >= 4


def test_the_release_set_repeats_no_older_question():
    older = [q for name in ("dev-v1", "seen-v1-heldout")
             for q in ev.load_questions(Path(f"evals/{name}.jsonl"))]  # fmt: skip
    seen = [(s.accession, s.quote) for q in older for s in q.gold_spans]
    for q in ev.load_questions(RELEASE):
        for place in [p for s in q.gold_spans for p in s.places]:
            assert not any(place.accession == a and (place.quote in b or b in place.quote)
                           for a, b in seen), q.id  # fmt: skip


def test_the_same_words_elsewhere_in_the_filing_count_as_one_source(conn):
    wrong = SPAN.model_copy(update={"section": "I-1", "quote": "not in the filing"})
    both = ev.Question(id="q", type="lookup", question="How large was NVIDIA Data Center revenue?",
                       gold_spans=[wrong.model_copy(update={"also": [ev.Place(**SPAN.model_dump(
                           exclude={"also"}))]})])  # fmt: skip
    find = ev.finder(conn, "", None)
    score, _ = ev.score_retrieval(conn, [both], find)
    plain, _ = ev.score_retrieval(conn, [both.model_copy(update={"gold_spans": [SPAN]})], find)
    assert score == plain
    assert score.questions == 1


def test_a_source_that_is_not_in_the_filings_is_named(conn):
    def problems(**more):
        return ev.check_sources(conn, [ev.Question(id="q", type="figure", question="?", **more)])

    assert problems(gold_spans=[SPAN], gold_facts=[FACT]) == []
    typo = SPAN.model_copy(update={"quote": QUOTE.replace("89.0", "98.0")})
    assert "quote not in" in problems(gold_spans=[typo])[0]
    assert problems(gold_facts=[FACT.model_copy(update={"length": "half"})])
    assert problems(gold_facts=[FACT.model_copy(update={"period_end": "2026-04-26"})])
    assert "names no source" in problems()[0]


@pytest.mark.parametrize("kind", ["run", "retrieval"])
def test_unchecked_release_questions_cannot_be_tried_out(loaded, questions, kind, capsys):
    assert cli.main(["eval", kind, "--questions", str(questions)]) == 1
    assert "still has to check 2" in capsys.readouterr().err


def test_only_a_named_decision_is_recorded_and_the_rest_is_kept(questions):
    with pytest.raises(BadRequest):
        review.mark(questions, "a", "correct", "  ", "")
    with pytest.raises(BadRequest):
        review.mark(questions, "a", "problem", "Owner", "")
    with pytest.raises(NotFound):
        review.mark(questions, "z", "correct", "Owner", "")
    before = review.read(questions)
    review.mark(questions, "a", "correct", "Owner", "")
    after = review.read(questions)
    assert after[1] == before[1]
    assert after[0]["checked_by"] == "Owner"
    assert after[0]["checked_at"]
    assert after[0]["notes"] == "kept"
    # Finding a problem later takes the check away.
    review.mark(questions, "a", "problem", "Owner", "Wrong year")
    assert ev.load_questions(questions)[0].checked_by is None
    assert review.read(questions)[0]["problem"] == "Wrong year"
    review.mark(questions, "a", "clear", "", "")
    assert "problem" not in review.read(questions)[0]


def test_the_page_shows_sources_and_takes_decisions_only_from_itself(conn, questions):
    server = review.make_server(conn, questions, port=0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        link.request(method, path, body and json.dumps(body), headers)
        reply = link.getresponse()
        return reply.status, reply.read().decode()

    try:
        status, page = ask("GET", "/")
        assert status == 200
        assert QUOTE in page
        assert "96,221" in page
        assert "#:~:text=" in page
        assert "</script><b>" not in page
        send = {"id": "a", "verdict": "correct", "name": "Owner"}
        kind = {"Content-Type": "application/json"}
        assert ask("POST", "/mark", send, Origin="https://evil.example", **kind)[0] == 403
        assert ask("POST", "/mark", send, Host=f"evil.example:{port}", **kind)[0] == 403
        assert ask("POST", "/mark", send, **{"Content-Type": "text/plain"})[0] == 403
        assert ev.load_questions(questions)[0].checked_by is None
        assert ask("POST", "/mark", {**send, "name": ""}, **kind)[0] == 400
        assert ask("POST", "/mark", send, Origin=f"http://localhost:{port}", **kind)[0] == 200
        assert ev.load_questions(questions)[0].checked_by == "Owner"
        assert '"checked_by": "Owner"' in ask("GET", "/")[1]
    finally:
        server.shutdown()
        server.server_close()


def test_the_words_around_a_quote_are_whole_sentences():
    text = ("First things. " * 40 + "THE QUOTE." + " We may borrow later." * 12
            + " There were no borrowings under the loan. Another point.\nNext part.")  # fmt: skip
    at = text.index("THE QUOTE.")
    lead, rest = review.before(text, at), review.after(text, at + len("THE QUOTE."))
    assert lead.startswith("First things.")
    assert rest.endswith("There were no borrowings under the loan.")
    assert review.after(
        "Q." + " It is." * 36 + " In the U.S. Virgin Islands too. Next.", 2
    ).endswith("too.")
    assert review.before("Short. Q", 7) == "Short. "
    assert review.after("Q", 1) == ""


def test_a_figure_is_shown_under_its_own_statement():
    text = ("BALANCE SHEETS\nCash | 5 | 4\nINCOME STATEMENTS\n(In millions)\n"
            "Three Months Ended | 2026 | 2025\nNet income | $ | 96,221 | $ | 1")  # fmt: skip
    head, line, number = review.find_row(text, FACT, "net income") or ([], "", "")
    assert head[0] == "INCOME STATEMENTS"
    assert head[-1].endswith("2026 | 2025")
    assert number in line


def test_every_figure_the_answer_names_is_shown():
    text = (
        "Net loss | (10,848) | (15,129)\nOutside owners | 185 | (368)\nIntel | (11,033) | (14,761)"
    )
    answer = "$11,033 million. The six-month loss was $14,761 million. The other line is $10,848."
    row = text.split("\n")[2]
    assert review.other_rows(text, row, answer) == ["Net loss | (10,848) | (15,129)"]
    assert review.other_rows(text, row, "$11,033 million.") == []
