"""Load filings and figures into the database. Safe to stop and rerun at any point."""

import gzip
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from filings import facts as fin
from filings.chunk import Chunk, chunk_section
from filings.companies import BY_CIK, COMPANIES, Company
from filings.db import Conn
from filings.edgar import Edgar, FilingRef, wanted
from filings.errors import FilingsError
from filings.parse import (
    PARSER_VERSION,
    Focus,
    Section,
    decode,
    fiscal_focus,
    html_to_text,
    split_sections,
)

Say = Callable[[str], None]


@dataclass
class Report:
    added: list[str] = field(default_factory=list)
    unchanged: int = 0
    failed: list[str] = field(default_factory=list)


def store_companies(conn: Conn) -> None:
    with conn.transaction(), conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO companies (cik, ticker, name) VALUES (%s, %s, %s)"
            " ON CONFLICT (cik) DO UPDATE SET ticker = excluded.ticker, name = excluded.name"
            " WHERE (companies.ticker, companies.name) IS DISTINCT FROM"
            " (excluded.ticker, excluded.name)",
            [(c.cik, c.ticker, c.name) for c in COMPANIES],
        )


def store_filing(
    conn: Conn,
    filing: FilingRef,
    focus: Focus,
    sections: Sequence[Section],
    *,
    chunks: Sequence[Sequence[Chunk]] | None = None,
    source_url: str = "",
    version: str = PARSER_VERSION,
) -> int:
    """Replace one filing in a single transaction, so readers never see half of one."""
    if not sections:
        raise FilingsError(f"{filing.accession} has no readable text.")
    split = chunks or [chunk_section(s.text) for s in sections]
    total = 0
    with conn.transaction(), conn.cursor() as cursor:
        cursor.execute("DELETE FROM filings WHERE accession = %s", (filing.accession,))
        cursor.execute(
            "INSERT INTO filings (accession, cik, form, period_end, filed_at, fiscal_year,"
            " fiscal_period, source_url, parser_version) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (filing.accession, filing.cik, filing.form, filing.period_end, filing.filed_at,
             focus.year, focus.period, source_url or filing.url, version),
        )  # fmt: skip
        for ordinal, (section, parts) in enumerate(zip(sections, split, strict=True)):
            row = cursor.execute(
                "INSERT INTO sections (accession, ordinal, item, title, text)"
                " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (filing.accession, ordinal, section.item, section.title, section.text),
            ).fetchone()
            if row is None:
                raise FilingsError("The database didn't return a section id.")
            cursor.executemany(
                "INSERT INTO chunks (section_id, ordinal, start_char, end_char, text)"
                " VALUES (%s, %s, %s, %s, %s)",
                [(row[0], n, c.start, c.end, c.text) for n, c in enumerate(parts)],
            )
            total += len(parts)
    return total


def ingest_company(conn: Conn, edgar: Edgar, company: Company, say: Say = print) -> Report:
    """Index this company's newest filings and figures. One bad filing doesn't stop the rest."""
    report = Report()
    held: dict[str, str] = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT accession, parser_version FROM filings WHERE cik = %s", (company.cik,)
        )
    }
    for filing in wanted(edgar.recent_filings(company.cik)):
        if held.get(filing.accession) == PARSER_VERSION:
            report.unchanged += 1
            continue
        try:
            html = decode(edgar.get(filing.url))
            sections = split_sections(html_to_text(html), filing.form)
            count = store_filing(conn, filing, fiscal_focus(html), sections)
            conn.commit()  # so a later failure can't undo this filing
        except Exception as error:  # reported by name, and the job carries on
            conn.rollback()
            report.failed.append(f"{company.ticker} {filing.form} {filing.period_end}: {error}")
            continue
        report.added.append(filing.accession)
        say(f"{company.ticker} {filing.form} {filing.period_end}: {len(sections)} sections,"
            f" {count} passages")  # fmt: skip
    try:
        refresh_facts(conn, company.cik, edgar.company_facts(company.cik))
        conn.commit()
    except Exception as error:  # figures from the last run stay in place
        conn.rollback()
        report.failed.append(f"{company.ticker} figures: {error}")
    return report


def refresh_facts(conn: Conn, cik: int, body: dict[str, Any]) -> bool:
    """Store a company's figures when they changed. Returns whether anything was written."""
    facts = fin.parse_company_facts(cik, body)
    known = {c for group in fin.CONCEPTS.values() for c in group}
    # Every figure is kept for the newest two years, where answers are checked against it.
    # Older years keep only the figures people can ask for by name.
    recent = date(max((f.period_end.year for f in facts), default=2000) - 2, 1, 1)
    facts = [f for f in facts if f.concept in known or f.period_end >= recent]
    row = conn.execute("SELECT count(*), max(filed) FROM facts WHERE cik = %s", (cik,)).fetchone()
    newest = max((f.filed for f in facts), default=None)
    if row and row[0] == len(facts) and row[1] == newest:
        return False
    fin.store_facts(conn, cik, facts)
    return True


def check_ciks(edgar: Edgar) -> list[str]:
    """Compare our company list with the SEC's own. An empty list means all match."""
    official = edgar.tickers()
    return [
        f"{c.ticker}: we have CIK {c.cik}, SEC has {official.get(c.ticker)}"
        for c in COMPANIES
        if official.get(c.ticker) != c.cik
    ]


def import_corpus(conn: Conn, path: Path, *, own_chunks: bool = True) -> list[int]:
    """Load saved filing text, for tests and local work without network access.

    With own_chunks=False the saved chunk boundaries are kept and the new chunk ids are
    returned in file order, which is the order of the saved vectors."""
    ids: list[int] = []
    store_companies(conn)
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            row = json.loads(line)
            if row["cik"] not in BY_CIK:
                continue
            filing = FilingRef(
                cik=row["cik"], accession=row["accession"], form=row["form"],
                period_end=date.fromisoformat(row["period_end"]),
                filed_at=date.fromisoformat(row["filed_at"]), document="",
            )  # fmt: skip
            sections = [Section(s["item"], s["title"], s["text"]) for s in row["sections"]]
            saved = [
                [Chunk(a, b, s["text"][a:b]) for _, a, b, *_ in s["chunks"]]
                for s in row["sections"]
            ]
            store_filing(
                conn, filing, Focus(row["fiscal_year"], row["fiscal_period"]), sections,
                chunks=None if own_chunks else saved, source_url=row["source_url"],
                version=row["parser_version"],
            )  # fmt: skip
            found = conn.execute(
                "SELECT c.id FROM chunks c JOIN sections s ON s.id = c.section_id"
                " WHERE s.accession = %s ORDER BY s.ordinal, c.ordinal", (filing.accession,),
            ).fetchall()  # fmt: skip
            ids += [int(r[0]) for r in found]
    conn.commit()
    return ids
