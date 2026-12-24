"""Ingestion against a pretend SEC."""

import httpx
import pytest

from filings import db, ingest
from filings.companies import BY_TICKER
from filings.edgar import Edgar
from filings.embed import embed_pending, pending
from filings.errors import FilingsError, Unavailable

LAM = BY_TICKER["LRCX"]
CONTACT = "Test Person test.person@filings.test"
PROSE = "We may face supply constraints that harm our business and results. " * 20
PAGE = f"""<ix:nonNumeric name="dei:DocumentFiscalYearFocus" id="a">2026</ix:nonNumeric>
<ix:nonNumeric name="dei:DocumentFiscalPeriodFocus" id="b">FY</ix:nonNumeric>
<p>Item 1. Business</p><p>{PROSE}</p><p>Item 1A. Risk Factors</p><p>{PROSE}</p>
<p>Item 7. MD&amp;A</p><p>{PROSE}</p>"""


class Sec:
    def __init__(self):
        self.seen = []
        self.broken = set()

    def __call__(self, request):
        self.seen.append(request)
        path = request.url.path
        if "submissions" in path:
            return httpx.Response(200, json={"filings": {"recent": {
                "form": ["10-K", "8-K", "10-K", "10-K/A"],
                "accessionNumber": ["1-26-1", "1-26-9", "1-25-1", "1-25-2"],
                "reportDate": ["2026-06-28", "2026-06-01", "2025-06-29", "2025-06-29"],
                "filingDate": ["2026-08-20", "2026-06-02", "2025-08-20", "2025-09-01"],
                "primaryDocument": ["a.htm", "b.htm", "c.htm", "d.htm"],
            }}})  # fmt: skip
        if "companyfacts" in path and "companyfacts" in self.broken:
            return httpx.Response(404)
        if "companyfacts" in path:
            return httpx.Response(200, json={"facts": {"us-gaap": {"Revenues": {
                "label": "Revenues", "units": {"USD": [{
                    "start": "2025-06-30", "end": "2026-06-28", "val": 5_000_000, "accn": "1-26-1",
                    "form": "10-K", "fy": 2026, "fp": "FY", "filed": "2026-08-20",
                }]}}}}})  # fmt: skip
        if path.rsplit("/", 1)[1] in self.broken:
            return httpx.Response(404)
        return httpx.Response(200, text=PAGE)


@pytest.fixture
def sec(monkeypatch):
    monkeypatch.setattr("filings.edgar.time.sleep", lambda _: None)
    return Sec()


@pytest.fixture
def edgar(sec):
    return Edgar(CONTACT, httpx.Client(transport=httpx.MockTransport(sec)))


@pytest.fixture
def lam(conn):
    yield LAM
    conn.rollback()
    conn.execute("DELETE FROM filings WHERE cik = %s", (LAM.cik,))
    conn.execute("DELETE FROM facts WHERE cik = %s", (LAM.cik,))
    conn.commit()


def test_a_rerun_changes_nothing(conn, edgar, sec, lam):
    first = ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    conn.commit()
    assert (first.added, first.failed) == (["1-26-1", "1-25-1"], [])
    before = conn.execute("SELECT accession, indexed_at FROM filings WHERE cik = %s ORDER BY 1",
                          (lam.cik,)).fetchall()  # fmt: skip
    sec.seen.clear()
    second = ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    after = conn.execute("SELECT accession, indexed_at FROM filings WHERE cik = %s ORDER BY 1",
                         (lam.cik,)).fetchall()  # fmt: skip
    assert (second.added, second.unchanged, before == after) == ([], 2, True)
    assert not any("Archives" in str(r.url) for r in sec.seen)


def test_only_whole_quarterly_reports_are_read_again_for_parser_v2_3(conn, edgar, lam):
    ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    conn.execute("UPDATE filings SET parser_version = 'v2.2' WHERE cik = %s", (lam.cik,))
    conn.execute("DELETE FROM sections WHERE ordinal > 0 AND accession LIKE '1-2%-1'")
    conn.execute("UPDATE sections SET item = 'all' WHERE accession = ANY(%s)",
                 (["1-26-1", "1-25-1"],))  # fmt: skip
    conn.execute("UPDATE filings SET form = '10-Q' WHERE accession = '1-26-1'")
    conn.execute((db.MIGRATIONS / "0004_named_parts.sql").read_bytes())
    held = dict(conn.execute("SELECT accession, parser_version FROM filings WHERE cik = %s",
                             (lam.cik,)).fetchall())  # fmt: skip
    assert held == {"1-26-1": "v2.2", "1-25-1": "v2.3"}


def test_only_whole_annual_reports_are_read_again_for_parser_v2_4(conn, edgar, lam):
    ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    conn.execute("UPDATE filings SET parser_version = 'v2.3' WHERE cik = %s", (lam.cik,))
    conn.execute("DELETE FROM sections WHERE ordinal > 0 AND accession = '1-26-1'")
    conn.execute("UPDATE sections SET item = 'all' WHERE accession = '1-26-1'")
    conn.execute((db.MIGRATIONS / "0006_annual_named_parts.sql").read_bytes())
    held = dict(conn.execute("SELECT accession, parser_version FROM filings WHERE cik = %s",
                             (lam.cik,)).fetchall())  # fmt: skip
    assert held == {"1-26-1": "v2.3", "1-25-1": "v2.4"}
    report = ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    assert (report.added, report.unchanged) == (["1-26-1"], 1)


def test_one_bad_filing_does_not_stop_the_others(conn, edgar, sec, lam):
    sec.broken = {"a.htm"}
    report = ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    assert report.added == ["1-25-1"]
    assert "2026-06-28" in report.failed[0]
    assert conn.execute("SELECT count(*) FROM facts WHERE cik = %s", (lam.cik,)).fetchone()[0]


@pytest.mark.parametrize("broken", ["c.htm", "companyfacts"])
def test_a_later_failure_keeps_what_was_already_loaded(conn, edgar, sec, lam, broken):
    sec.broken = {broken}
    report = ingest.ingest_company(conn, edgar, lam, say=lambda _: None)
    conn.commit()
    stored = {
        row[0] for row in conn.execute("SELECT accession FROM filings WHERE cik = %s", (lam.cik,))
    }
    assert len(report.failed) == 1
    assert stored == set(report.added) != set()


def test_every_request_names_a_contact_and_only_reaches_sec(edgar, sec):
    edgar.get("https://www.sec.gov/x")
    assert CONTACT in sec.seen[0].headers["user-agent"]
    for url in ("https://evil.example/x", "http://www.sec.gov/x", "https://www.sec.gov.evil.com/"):
        with pytest.raises(FilingsError):
            edgar.get(url)
    assert len(sec.seen) == 1


def test_a_refusal_never_repeats_the_contact(monkeypatch):
    refused = Edgar(CONTACT, httpx.Client(transport=httpx.MockTransport(
        lambda _: httpx.Response(403))))  # fmt: skip
    with pytest.raises(Unavailable) as error:
        refused.get("https://www.sec.gov/x")
    assert "test.person" not in str(error.value)
    with pytest.raises(FilingsError):
        Edgar("")


def test_embedding_resumes_where_the_quota_stopped_it(conn, make_gateway, provider):
    model = "openrouter:test/embed:free"

    def vectors(count):
        rows = [{"index": i, "embedding": [0.1, 0.2, 0.3]} for i in range(count)]
        return httpx.Response(200, json={"data": rows})

    provider.replies = [vectors(500) for _ in range(3)]
    options = {"embedding_batch": 500, "free_requests_per_day": 5}  # ingest gets 2
    first = embed_pending(conn, make_gateway(**options), say=lambda _: None)
    assert (first.done, first.requests, first.left) == (1000, 2, pending(conn, model))
    assert "Resets" in first.stopped
    sent = provider.requests[0][1]["input"][0]
    assert sent.startswith("AMD | 10-Q | quarter ended 2026-06-27 | ")
    conn.execute("DELETE FROM ai_budget")
    provider.replies = [vectors(500), vectors(433)]
    second = embed_pending(conn, make_gateway(**options), say=lambda _: None)
    assert (second.done, second.left, second.stopped) == (933, 0, "")
    conn.execute("DELETE FROM embeddings WHERE model = %s", (model,))
    conn.commit()
