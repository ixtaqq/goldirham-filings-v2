"""Find passages: Postgres full text and vectors, merged, one filing at a time."""

import re
from collections.abc import Callable, Sequence
from datetime import date
from itertools import zip_longest
from typing import Any, Literal

from pydantic import BaseModel, Field

from filings.chunk import table_headings
from filings.companies import BY_TICKER, COMPANIES
from filings.db import Conn
from filings.errors import NotFound
from filings.resolve import Filing, Scope, sections_for, topic_text, without_filing

RRF = 60
# A place in the ranking by meaning counts half as much as the same place in the ranking by words.
MEANING = 0.5
CANDIDATES = 50
# When the question names no filing, each newer filing of the same company costs 10%.
RECENCY = 0.9
QueryVector = Callable[[str], list[float] | None]
Mode = Literal["hybrid", "keyword"]

COLUMNS = """
    c.id, co.ticker, f.form, f.accession, f.period_end, f.fiscal_year, f.fiscal_period,
    s.item, s.title, c.start_char, c.end_char, c.text, f.source_url, s.text
"""
JOINS = """
    chunks c JOIN sections s ON s.id = c.section_id
    JOIN filings f ON f.accession = s.accession JOIN companies co ON co.cik = f.cik
"""


class Passage(BaseModel):
    """Words from a filing, with where they are. `section` offsets are exact."""

    passage_id: int | None = None
    ticker: str
    company: str
    form: str
    accession: str
    period_end: date
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    section: str
    section_title: str
    start: int
    end: int
    text: str
    source_url: str
    table_headings: list[str] = Field(
        default_factory=list, description="Column headings, when the passage starts mid-table"
    )


class SearchResult(BaseModel):
    passages: list[Passage]
    mode: Mode


def load_filings(conn: Conn) -> list[Filing]:
    rows = conn.execute(
        "SELECT f.accession, co.ticker, f.form, f.period_end, f.filed_at, f.fiscal_year,"
        " f.fiscal_period FROM filings f JOIN companies co ON co.cik = f.cik"
        " ORDER BY f.period_end DESC, f.filed_at DESC"
    ).fetchall()
    return [Filing(*row) for row in rows]


# Rank by how rare each matched word is in the filings being searched, so "OpenAI" outweighs
# "year". Any word may match: requiring all of them finds nothing for a real question.
BY_WORDS = f"""
WITH docs AS MATERIALIZED (
    SELECT c.id, f.accession, c.tsv FROM {JOINS}
    WHERE f.accession = ANY(%s) AND (%s::text[] IS NULL OR s.item = ANY(%s))
),
terms AS (
    SELECT DISTINCT quote_literal(lexeme)::tsquery AS term
    FROM unnest(to_tsvector('english', %s))
),
hits AS (
    SELECT docs.id, docs.accession, term, ts_rank(docs.tsv, term) AS rank
    FROM docs JOIN terms ON docs.tsv @@ term
),
weights AS (
    SELECT term, ln(1 + (SELECT count(*) FROM docs)::float / count(*)) AS weight
    FROM hits GROUP BY term
)
SELECT id, accession FROM hits JOIN weights USING (term)
GROUP BY id, accession ORDER BY sum(rank * weight) DESC, id LIMIT %s
"""


# Words that ask rather than name a topic. They are rare in filings, so ranking by rarity would
# treat them as the subject. Postgres already ignores "how", "what", "did" and the like.
ASKING = re.compile(
    r"\b(?:many|much|according|report(?:s|ed)?|disclos\w*|says?|describe[sd]?|mention(?:s|ed)?"
    r"|per|based)\b",
    re.I,
)


def keywords(question: str) -> str:
    """The topic, without the words that only ask, and without the company names and filing
    words that the scope already covers."""
    text = ASKING.sub(" ", topic_text(question))
    for company in COMPANIES:
        for name in (company.name, company.ticker):
            text = re.sub(rf"(?<!\w){re.escape(name)}(?:['\u2019]s)?(?!\w)", " ", text)
    return text


def fuse(words: Sequence[int], meaning: Sequence[int] = ()) -> list[tuple[int, float]]:
    scores: dict[int, float] = {}
    for weight, ranking in ((1, words), (MEANING, meaning)):
        for place, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + weight / (RRF + place)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


def interleave(rankings: Sequence[Sequence[int]]) -> list[int]:
    """The first of each, then the second of each, so no filing crowds out another."""
    merged: dict[int, None] = {}
    for tier in zip_longest(*rankings):
        merged.update((item, None) for item in tier if item is not None)
    return list(merged)


def search(
    conn: Conn,
    query: str,
    scope: Scope,
    *,
    k: int = 8,
    model: str = "",
    query_vector: QueryVector | None = None,
) -> SearchResult:
    """Passages for the question inside its scope. Falls back to words alone when there is
    no vector for the query, and says which kind of search it was."""
    text = topic_text(query) if scope.kind == "comparison" else query
    vector = query_vector(without_filing(query)) if query_vector else None
    if scope.narrowed and len(scope.filings) > 1:
        groups = [[f.accession] for f in scope.filings]
    elif len(scope.tickers) > 1:
        groups = [[f.accession for f in scope.filings if f.ticker == t] for t in scope.tickers]
    else:
        groups = [scope.accessions]
    sections = scope.sections or sections_for(scope.topics)
    exact = bool(scope.sections)
    ages = {} if scope.narrowed else _ages(scope.filings)
    words = keywords(text)
    # When the topic is nowhere in the filings, any word of the question is better than nothing.
    rankings = [
        _rank(conn, words, vector, model, group, sections, ages, exact)
        or _rank(conn, text, vector, model, group, sections, ages, exact)
        for group in groups
        if group
    ]
    ids = interleave(rankings)[:k]
    return SearchResult(passages=by_ids(conn, ids), mode="hybrid" if vector else "keyword")


def _ages(filings: Sequence[Filing]) -> dict[str, int]:
    seen: dict[str, int] = {}
    ages = {}
    for filing in filings:
        ages[filing.accession] = seen.get(filing.ticker, 0)
        seen[filing.ticker] = ages[filing.accession] + 1
    return ages


def _rank(
    conn: Conn,
    words: str,
    vector: list[float] | None,
    model: str,
    accessions: list[str],
    sections: list[str],
    ages: dict[str, int],
    exact: bool = False,
) -> list[int]:
    inside = "f.accession = ANY(%s) AND (%s::text[] IS NULL OR s.item = ANY(%s))"
    params: list[Any] = [accessions, sections or None, sections or None]
    found: dict[int, str] = {}
    rankings: list[list[int]] = []
    rows = conn.execute(BY_WORDS, [*params, words, CANDIDATES]).fetchall()
    found.update((int(r[0]), r[1]) for r in rows)
    rankings.append([int(r[0]) for r in rows])
    if vector:
        rows = conn.execute(
            f"SELECT c.id, f.accession FROM {JOINS}"
            " JOIN embeddings e ON e.chunk_id = c.id AND e.model = %s"
            f" WHERE {inside} ORDER BY e.vector <=> %s::halfvec, c.id LIMIT %s",
            [model, *params, to_halfvec(vector), CANDIDATES],
        ).fetchall()
        found.update((int(r[0]), r[1]) for r in rows)
        rankings.append([int(r[0]) for r in rows])
    if not any(rankings) and sections and not exact:
        return _rank(conn, words, vector, model, accessions, [], ages)
    fused = [(i, score * RECENCY ** ages.get(found[i], 0)) for i, score in fuse(*rankings)]
    return [i for i, _ in sorted(fused, key=lambda pair: (-pair[1], pair[0]))]


def to_halfvec(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.6g}" for x in vector) + "]"


def by_ids(conn: Conn, ids: Sequence[int]) -> list[Passage]:
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM {JOINS} WHERE c.id = ANY(%s)", (list(ids),)
    ).fetchall()
    found = {int(row[0]): _passage(row) for row in rows}
    return [found[i] for i in ids if i in found]


def _passage(row: Sequence[Any]) -> Passage:
    return Passage(
        passage_id=int(row[0]), ticker=row[1], company=BY_TICKER[row[1]].name, form=row[2],
        accession=row[3], period_end=row[4], fiscal_year=row[5], fiscal_period=row[6],
        section=row[7], section_title=row[8], start=row[9], end=row[10], text=row[11],
        source_url=row[12], table_headings=table_headings(row[13], row[9]),
    )  # fmt: skip


def get_passage(
    conn: Conn,
    *,
    passage_id: int | None = None,
    accession: str | None = None,
    section: str | None = None,
    start: int | None = None,
    end: int | None = None,
    around: int = 0,
) -> Passage:
    """One passage by id, or an exact span of a section, with `around` characters each side."""
    if passage_id is not None:
        found = by_ids(conn, [passage_id])
        if not found:
            raise NotFound("There is no passage with that id.")
        if not around:
            return found[0]
        base = found[0]
        accession, section, start, end = base.accession, base.section, base.start, base.end
    if accession is None or section is None or start is None or end is None:
        raise NotFound("Give a passage id, or an accession, section, start and end.")
    row = conn.execute(
        "SELECT co.ticker, f.form, f.period_end, f.fiscal_year, f.fiscal_period, s.title, s.text,"
        " f.source_url FROM sections s JOIN filings f ON f.accession = s.accession"
        " JOIN companies co ON co.cik = f.cik WHERE s.accession = %s AND s.item = %s",
        (accession, section),
    ).fetchone()
    if row is None:
        raise NotFound("That filing or section isn't in the index.")
    text: str = row[6]
    if not 0 <= start < end <= len(text):
        raise NotFound(f"That span is outside the section, which has {len(text)} characters.")
    low, high = max(0, start - around), min(len(text), end + around)
    return Passage(
        passage_id=passage_id, ticker=row[0], company=BY_TICKER[row[0]].name, form=row[1],
        accession=accession, period_end=row[2], fiscal_year=row[3], fiscal_period=row[4],
        section=section, section_title=row[5], start=low, end=high, text=text[low:high],
        source_url=row[7], table_headings=table_headings(text, low),
    )  # fmt: skip
