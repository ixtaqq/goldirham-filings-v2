"""A polite client for SEC EDGAR: named contact, limited rate, SEC addresses only."""

import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, cast
from urllib.parse import urlsplit

import httpx

from filings.errors import FilingsError, NotFound, Unavailable

Form = Literal["10-K", "10-Q"]
FORMS: tuple[Form, ...] = ("10-K", "10-Q")
HOSTS = frozenset({"www.sec.gov", "data.sec.gov"})
SECONDS_BETWEEN_REQUESTS = 1 / 6
ATTEMPTS = 4


@dataclass(frozen=True)
class FilingRef:
    cik: int
    accession: str
    form: Form
    period_end: date
    filed_at: date
    document: str

    @property
    def url(self) -> str:
        folder = self.accession.replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{folder}/{self.document}"


class Edgar:
    def __init__(self, contact: str, http: httpx.Client | None = None) -> None:
        if "@" not in contact or contact.endswith("@example.com"):
            raise FilingsError(
                "SEC needs a real name and email with each request. Set SEC_CONTACT in .env."
            )
        self.http = http or httpx.Client(timeout=40, follow_redirects=False)
        self.headers = {"User-Agent": f"Goldirham Filings {contact}"}
        self._last = 0.0

    def get(self, url: str) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in HOSTS:
            raise FilingsError(f"Refusing to fetch {url}: it isn't an SEC address.")
        reason = "no response"
        for attempt in range(ATTEMPTS):
            wait = self._last + SECONDS_BETWEEN_REQUESTS - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                response = self.http.get(url, headers=self.headers)
            except httpx.HTTPError as error:
                reason = type(error).__name__
            else:
                if response.status_code == 200:
                    return response.content
                reason = f"HTTP {response.status_code}"
                if response.status_code == 403:
                    raise Unavailable("SEC refused the request. Check SEC_CONTACT in .env.")
                if response.status_code == 404:
                    raise NotFound(f"SEC has nothing at {url} (HTTP 404).")
                if response.status_code not in (429, 500, 502, 503, 504):
                    break
            time.sleep(2**attempt)
        raise Unavailable(f"SEC didn't return {url} ({reason}).")

    def json(self, url: str) -> dict[str, Any]:
        import json

        return cast(dict[str, Any], json.loads(self.get(url)))

    def recent_filings(self, cik: int) -> list[FilingRef]:
        """This company's 10-K and 10-Q filings, newest first. Amendments are left out."""
        body = self.json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        return parse_submissions(cik, body)

    def company_facts(self, cik: int) -> dict[str, Any]:
        return self.json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")

    def labels(self, filing: FilingRef, html: str) -> str:
        """The file that names what a filing tags. Microsoft keeps the names in its schema.
        Empty when there is neither, so a figure still loads under its tag's own words."""
        schema = re.search(r'schemaRef\b[^>]*href="([\w.-]+)\.xsd"', html)
        if schema is None:
            return ""
        folder = filing.url.rsplit("/", 1)[0]
        for name in (f"{schema[1]}_lab.xml", f"{schema[1]}.xsd"):
            try:
                return self.get(f"{folder}/{name}").decode("utf-8", errors="replace")
            except NotFound:
                continue
        return ""

    def tickers(self) -> dict[str, int]:
        body = self.json("https://www.sec.gov/files/company_tickers.json")
        return {row["ticker"]: int(row["cik_str"]) for row in body.values()}


def parse_submissions(cik: int, body: dict[str, Any]) -> list[FilingRef]:
    recent = body["filings"]["recent"]
    found = []
    for i, form in enumerate(recent["form"]):
        if form not in FORMS or not recent["reportDate"][i]:
            continue
        found.append(
            FilingRef(
                cik=cik,
                accession=recent["accessionNumber"][i],
                form=form,
                period_end=date.fromisoformat(recent["reportDate"][i]),
                filed_at=date.fromisoformat(recent["filingDate"][i]),
                document=recent["primaryDocument"][i],
            )
        )
    return sorted(found, key=lambda f: (f.period_end, f.filed_at), reverse=True)


def wanted(filings: list[FilingRef], annual: int = 2, quarterly: int = 6) -> list[FilingRef]:
    """The newest filings of each kind that the index should hold."""
    picked = [f for f in filings if f.form == "10-K"][:annual]
    picked += [f for f in filings if f.form == "10-Q"][:quarterly]
    return sorted(picked, key=lambda f: f.period_end, reverse=True)
