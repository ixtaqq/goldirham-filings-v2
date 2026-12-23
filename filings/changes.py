"""Comparisons between two stored filings, computed once and kept."""

from datetime import date

from pydantic import BaseModel

from filings.companies import BY_TICKER
from filings.compare import ENGINE_VERSION, Change, Comparison, compare
from filings.db import Conn
from filings.errors import BadRequest, NotFound
from filings.parse import SECTION_TITLES, WHOLE_DOCUMENT, section_in
from filings.resolve import Filing
from filings.search import Passage, load_filings


class FilingInfo(BaseModel):
    accession: str
    ticker: str
    company: str
    form: str
    period_end: date
    filed_at: date
    fiscal_year: int | None
    fiscal_period: str | None
    label: str


class FilingComparison(BaseModel):
    section: str
    section_title: str
    old: FilingInfo
    new: FilingInfo
    old_section: str
    new_section: str
    result: Comparison


def info(filing: Filing) -> FilingInfo:
    return FilingInfo(
        accession=filing.accession, ticker=filing.ticker, company=BY_TICKER[filing.ticker].name,
        form=filing.form, period_end=filing.period_end, filed_at=filing.filed_at,
        fiscal_year=filing.fiscal_year, fiscal_period=filing.fiscal_period, label=filing.label,
    )  # fmt: skip


def compare_filings(
    conn: Conn, first: str, second: str, section: str = "risk factors"
) -> FilingComparison:
    """Compare one section across two filings of a company, older one first."""
    held = {f.accession: f for f in load_filings(conn)}
    if first not in held or second not in held:
        raise NotFound("One of those filings isn't in the index. See the coverage list.")
    if first == second:
        raise BadRequest("Choose two different filings.")
    old, new = sorted((held[first], held[second]), key=lambda f: (f.period_end, f.filed_at))
    if old.ticker != new.ticker:
        raise BadRequest("Choose two filings from the same company.")
    old_item, new_item = section_in(section, old.form), section_in(section, new.form)
    if not old_item or not new_item:
        raise BadRequest(
            "Choose a section both filings have, such as 'risk factors' or 'management discussion'."
        )
    old_text, new_text = _text(conn, old, old_item), _text(conn, new, new_item)
    key = f"{old_item}:{new_item}"
    row = conn.execute(
        "SELECT result FROM comparisons WHERE old_accession = %s AND new_accession = %s"
        " AND section = %s AND engine_version = %s",
        (old.accession, new.accession, key, ENGINE_VERSION),
    ).fetchone()
    if row:
        result = Comparison.model_validate(row[0])
    else:
        result = compare(old_text, new_text)
        conn.execute(
            "INSERT INTO comparisons (old_accession, new_accession, section, engine_version,"
            " result) VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (old.accession, new.accession, key, ENGINE_VERSION, result.model_dump_json()),
        )
        conn.commit()
    return FilingComparison(
        section=section, section_title=SECTION_TITLES[new.form][new_item], old=info(old),
        new=info(new), old_section=old_item, new_section=new_item, result=result,
    )  # fmt: skip


def _text(conn: Conn, filing: Filing, item: str) -> str:
    row = conn.execute(
        "SELECT text FROM sections WHERE accession = %s AND item = %s", (filing.accession, item)
    ).fetchone()
    if row:
        return str(row[0])
    whole = conn.execute(
        "SELECT 1 FROM sections WHERE accession = %s AND item = %s",
        (filing.accession, WHOLE_DOCUMENT),
    ).fetchone()
    reason = "has no Item headings to split on" if whole else "doesn't have that section"
    raise NotFound(f"The {filing.label} {reason}, so it can't be compared.")


def as_passages(
    conn: Conn, found: FilingComparison, limit: int
) -> list[tuple[Change, str, Passage]]:
    """The top changes as citable passages: (change, 'old' or 'new', passage)."""
    out: list[tuple[Change, str, Passage]] = []
    urls: dict[str, str] = dict(
        conn.execute(
            "SELECT accession, source_url FROM filings WHERE accession = ANY(%s)",
            ([found.old.accession, found.new.accession],),
        ).fetchall()
    )
    for change in found.result.changes[:limit]:
        for side, filing, item, text, start, end in (
            ("old", found.old, found.old_section, change.old_text, change.old_start,
             change.old_end),
            ("new", found.new, found.new_section, change.new_text, change.new_start,
             change.new_end),
        ):  # fmt: skip
            if text is None or start is None or end is None:
                continue
            out.append((change, side, Passage(
                ticker=filing.ticker, company=filing.company, form=filing.form,
                accession=filing.accession, period_end=filing.period_end,
                fiscal_year=filing.fiscal_year, fiscal_period=filing.fiscal_period, section=item,
                section_title=SECTION_TITLES[filing.form][item], start=start, end=end, text=text,
                source_url=urls[filing.accession],
            )))  # fmt: skip
    return out
