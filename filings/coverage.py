"""What the index holds, how fresh it is, and what is missing."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from filings.changes import FilingInfo, info
from filings.companies import COMPANIES
from filings.db import Conn
from filings.parse import WHOLE_DOCUMENT
from filings.search import load_filings


class CompanyCoverage(BaseModel):
    ticker: str
    name: str
    filings: list[FilingInfo]
    newest_period: date | None
    passages: int
    embedded: int
    figures: int


class Coverage(BaseModel):
    companies: list[CompanyCoverage]
    filings: int
    passages: int
    last_indexed: datetime | None
    gaps: list[str] = Field(description="Known gaps, in plain sentences")


def coverage(conn: Conn, model: str) -> Coverage:
    held = load_filings(conn)
    passages = _counts(
        conn, "SELECT co.ticker, count(*) FROM chunks c JOIN sections s ON s.id = c.section_id"
        " JOIN filings f ON f.accession = s.accession JOIN companies co ON co.cik = f.cik"
        " GROUP BY 1",
    )  # fmt: skip
    embedded = _counts(
        conn, "SELECT co.ticker, count(*) FROM embeddings e JOIN chunks c ON c.id = e.chunk_id"
        " JOIN sections s ON s.id = c.section_id JOIN filings f ON f.accession = s.accession"
        " JOIN companies co ON co.cik = f.cik WHERE e.model = %s GROUP BY 1", model,
    )  # fmt: skip
    figures = _counts(
        conn, "SELECT co.ticker, count(*) FROM facts x JOIN companies co ON co.cik = x.cik"
        " GROUP BY 1",
    )  # fmt: skip
    whole = {
        row[0]
        for row in conn.execute("SELECT accession FROM sections WHERE item = %s", (WHOLE_DOCUMENT,))
    }
    gaps = []
    companies = []
    for company in COMPANIES:
        mine = [f for f in held if f.ticker == company.ticker]
        if not mine:
            gaps.append(f"{company.name} isn't indexed yet.")
        gaps += [
            f"The {f.label} has no Item headings, so it is indexed as one section."
            for f in mine
            if f.accession in whole
        ]
        companies.append(CompanyCoverage(
            ticker=company.ticker, name=company.name, filings=[info(f) for f in mine],
            newest_period=mine[0].period_end if mine else None,
            passages=passages.get(company.ticker, 0), embedded=embedded.get(company.ticker, 0),
            figures=figures.get(company.ticker, 0),
        ))  # fmt: skip
    total, vectors = sum(passages.values()), sum(embedded.values())
    if vectors < total:
        gaps.append(
            f"{total - vectors:,} of {total:,} passages have no embedding yet, so searches there"
            " match words only."
        )
    row = conn.execute("SELECT max(indexed_at) FROM filings").fetchone()
    return Coverage(
        companies=companies, filings=len(held), passages=total,
        last_indexed=row[0] if row else None, gaps=gaps,
    )  # fmt: skip


def _counts(conn: Conn, sql: str, *params: str) -> dict[str, int]:
    return {row[0]: int(row[1]) for row in conn.execute(sql.encode(), params)}
