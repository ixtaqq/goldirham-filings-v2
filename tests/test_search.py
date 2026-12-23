"""The retrieval gate: real filings, stored vectors, v1's hand-checked quotes. No model."""

import json
import re
from pathlib import Path

import numpy as np
import pytest

from filings import evaluate as ev
from filings.errors import NotFound
from filings.resolve import resolve
from filings.search import fuse, get_passage, interleave, keywords, load_filings, search

EVALS = Path(__file__).parent.parent / "evals"


@pytest.fixture(scope="module")
def vectors():
    questions = json.loads((EVALS / "fixtures/manifest.json").read_text("utf-8"))["questions"]
    stored = np.load(EVALS / "fixtures/query_vectors.npy").astype(float).tolist()
    return dict(zip(questions, stored, strict=True))


@pytest.fixture
def questions(conn):
    """Only questions whose accepted quotes are all in the fixture's 11 filings."""
    return [
        q for q in ev.load_questions(EVALS / "dev-v1.jsonl")
        if q.gold_spans and len(ev.locate(conn, q.gold_spans)) == len(q.gold_spans)
    ]  # fmt: skip


BASELINE = json.loads((EVALS / "baseline.json").read_text("utf-8"))


@pytest.mark.parametrize("mode", ["keyword", "hybrid"])
def test_retrieval_holds_its_baseline(conn, questions, vectors, mode):
    vector = vectors.get if mode == "hybrid" else None
    score, _ = ev.score_retrieval(conn, questions, ev.finder(conn, "nomic", vector))
    assert score.questions == BASELINE[mode]["questions"]
    assert ev.gate(score, ev.RetrievalScore(**BASELINE[mode])) == [], score


def test_a_broken_retriever_fails_the_gate(conn, questions):
    find = ev.finder(conn)
    score, _ = ev.score_retrieval(conn, questions, lambda q, s: find(q, s)[5:])
    assert ev.gate(score, ev.RetrievalScore(**BASELINE["keyword"])) != []


@pytest.mark.parametrize(("question", "topic"), [
    ("According to its 10-Q, how much inventory did Micron report?", "inventory"),
    ("How many employees does NVIDIA say it has, per its latest 10-K?", "employees"),
    ("Which export controls are described, mentioned or disclosed by AMD?", "export controls"),
    ("What does Intel say about usage-based pricing and financial reporting?",
     "usage pricing financial reporting"),
])  # fmt: skip
def test_words_that_only_ask_are_not_searched(question, topic):
    """They are rare in filings, so ranking by rarity would treat them as the subject."""
    asking = {"according", "much", "many", "report", "say", "per", "described", "mentioned",
              "disclosed", "based"}  # fmt: skip
    kept = set(re.findall(r"[a-z]+", keywords(question).lower()))
    assert not kept & asking
    assert set(topic.split()) <= kept


@pytest.mark.parametrize("question", [
    "What did NVIDIA say about it?",
    "How much did NVIDIA report, and what was mentioned?",
    "How many zebras does NVIDIA report?",
])  # fmt: skip
def test_a_question_with_no_topic_to_find_still_searches(conn, question):
    assert search(conn, question, resolve(question, load_filings(conn))).passages


def test_no_filing_is_crowded_out():
    assert interleave([[1, 2, 3], [9], [1, 7]]) == [1, 9, 2, 7, 3]
    assert [i for i, _ in fuse([1, 2], [2, 3])] == [2, 1, 3]


def test_meaning_adds_to_words_but_does_not_outrank_them():
    """Counting both the same pushed the right passage down the list. See docs/decisions.md."""
    assert [i for i, _ in fuse([1, 2], [3, 4])] == [1, 2, 3, 4]


def test_a_passage_is_the_exact_text_of_its_section(conn):
    row = conn.execute("SELECT id FROM chunks ORDER BY id LIMIT 1 OFFSET 40").fetchone()
    found = get_passage(conn, passage_id=row[0], around=200)
    section = conn.execute(
        "SELECT text FROM sections WHERE accession = %s AND item = %s",
        (found.accession, found.section),
    ).fetchone()[0]
    assert section[found.start : found.end] == found.text
    with pytest.raises(NotFound):
        get_passage(conn, accession=found.accession, section=found.section, start=5, end=10**9)
