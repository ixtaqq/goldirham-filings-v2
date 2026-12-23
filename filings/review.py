"""The page where the owner checks release questions against the filings.

It runs on the owner's own computer and can't be reached from another one. Only a click on that
page fills in `checked_by`, so no other code may call `mark`.
"""

import json
import os
import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import quote as encode

from filings.db import Conn
from filings.errors import BadRequest, FilingsError, NotFound
from filings.evaluate import GoldFact, GoldSpan, load_questions
from filings.parse import SECTION_TITLES
from filings.search import load_filings
from filings.verify import find_quote

PAGE = Path("evals/review.html")
PORT = 8765
AROUND = 260
SENTENCE = re.compile(r"(?<!\b[A-Z])[.;]\s+(?=[A-Z•▪])|\n")  # "U.S. Virgin Islands" isn't an end
TITLE = re.compile(r"(?i)statements? of|(income|cash flows?) statements|balance sheets?")
NAMES = {
    "gross profit": r"gross (profit|margin)",
    "income tax expense": r"income tax",
    "inventory": r"inventor",
    "net income": r"net (income|loss)",
    "operating cash flow": r"operating activities",
    "operating income": r"operating income|income from operations",
    "share repurchases": r"repurchase",
}

Row = dict[str, Any]


def read(path: Path) -> list[Row]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def mark(path: Path, key: str, verdict: str, name: str, note: str) -> Row:
    """Record one decision by the owner. The file is replaced whole, so it can't be cut short."""
    rows = read(path)
    row = next((r for r in rows if r["id"] == key), None)
    if row is None:
        raise NotFound(f"There is no question {key}.")
    name, note = name.strip(), note.strip()
    if verdict not in ("correct", "problem", "clear"):
        raise BadRequest("Unknown decision.")
    if verdict == "correct" and not name:
        raise BadRequest("Enter your name first.")
    if verdict == "problem" and not note:
        raise BadRequest("Say what is wrong first.")
    right = verdict == "correct"
    row["checked_by"] = name[:80] if right else None
    row["checked_at"] = str(date.today()) if right else None
    row.pop("problem", None)
    if verdict == "problem":
        row["problem"] = note[:1000]
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    draft = path.with_suffix(".tmp")
    draft.write_text(text, encoding="utf-8", newline="\n")
    os.replace(draft, path)
    return row


def find_row(text: str, fact: GoldFact, name: str) -> tuple[list[str], str, str] | None:
    """The line of a financial statement that holds the figure, and the headings above it."""
    value = abs(Decimal(fact.value))
    shown = [f"{value / scale:,.0f}" for scale in (10**6, 10**3) if value % scale == 0]
    label = re.compile(NAMES.get(name, re.escape(name)), re.I)
    lines = text.split("\n")
    for number in shown:
        cell = re.compile(rf"(?<![\d,.]){re.escape(number)}(?![\d,.])")
        for at, line in enumerate(lines):
            if not ("|" in line and cell.search(line) and label.search(line.split("|")[0])):
                continue
            for top in range(at, max(-1, at - 90), -1):
                if "|" not in lines[top] and len(lines[top]) < 120 and TITLE.search(lines[top]):
                    head = [x for x in lines[top : min(top + 6, at)] if x.strip()]
                    last = next((n for n, x in enumerate(head, 1) if re.search(r"20\d\d.*20\d\d",
                                                                             x)), 4)  # fmt: skip
                    return head[:last], line, number
    return None


def other_rows(text: str, line: str, answer: str) -> list[str]:
    """Nearby rows that hold a figure the expected answer names and `line` doesn't."""
    lines = text.split("\n")
    at = lines.index(line)
    near = [x for x in lines[max(0, at - 8) : at + 9] if "|" in x]
    named = [n for n in re.findall(r"\d{1,3}(?:,\d{3})+", answer) if n not in line]
    return [x for x in near if any(re.search(rf"(?<![\d,.]){n}(?![\d,.])", x) for n in named)]


def before(text: str, at: int) -> str:
    """Whole sentences leading up to the quote."""
    start = max(0, at - AROUND)
    ends = [m.end() for m in SENTENCE.finditer(text, max(0, start - 3 * AROUND), start + 1)]
    return text[ends[-1] if ends else start : at]


def after(text: str, at: int) -> str:
    """Whole sentences following the quote. Cutting one short once hid the part that mattered."""
    end = SENTENCE.search(text, min(len(text), at + AROUND), at + 4 * AROUND)
    return text[at : end.start() + 1 if end else at + 4 * AROUND]


def link(url: str, start: str, end: str = "") -> str:
    """Opens the filing on SEC's site and, in most browsers, jumps to the words."""
    parts = [encode(x, safe="").replace("-", "%2D") for x in (start, end) if x]
    return f"{url}#:~:text={','.join(parts)}"


def page_data(conn: Conn, path: Path) -> list[Row]:
    filings = {f.accession: f for f in load_filings(conn)}
    urls: dict[str, str] = dict(
        conn.execute("SELECT accession, source_url FROM filings").fetchall()
    )
    texts: dict[str, dict[str, str]] = {}

    def sections(accession: str) -> dict[str, str]:
        if accession not in texts:
            found = conn.execute(
                "SELECT item, text FROM sections WHERE accession = %s", (accession,)
            )
            texts[accession] = dict(found.fetchall())
        return texts[accession]

    def where(accession: str, item: str) -> str:
        filing = filings[accession]
        title = SECTION_TITLES[filing.form].get(item, "")
        return f"{filing.label}{f', {title}' if title else ''}"

    def words(place: GoldSpan) -> Row:
        text = sections(place.accession).get(place.section, "")
        at = find_quote(place.quote, text)
        if not at:
            return {"missing": True, "where": where(place.accession, place.section)}
        said = text[at[0] : at[1]]
        split = said.split()
        return {
            "where": where(place.accession, place.section),
            "url": link(urls[place.accession], " ".join(split[:6]), " ".join(split[-6:])),
            "before": before(text, at[0]), "quote": said, "after": after(text, at[1]),
            "also": sorted({SECTION_TITLES[filings[p.accession].form][p.section]
                            for p in place.also if p.section != place.section}),
            "again": [p.quote for p in place.also if p.section == place.section],
        }  # fmt: skip

    def figure(fact: GoldFact, source: Row, answer: str) -> Row:
        for item, text in sections(source["accession"]).items():
            if found := find_row(text, fact, source["name"]):
                head, line, number = found
                return {
                    "where": where(source["accession"], item), "head": head, "line": line,
                    "number": number, "url": link(urls[source["accession"]], number),
                    "others": other_rows(text, line, answer),
                }  # fmt: skip
        return {"missing": True, "where": filings[source["accession"]].label}

    rows = []
    for raw, q in zip(read(path), load_questions(path), strict=True):
        sources = [words(span) for span in q.gold_spans]
        sources += [figure(fact, raw["figure"], q.gold_answer) for fact in q.gold_facts]
        rows.append({
            "id": q.id, "type": q.type, "question": q.question, "answer": q.gold_answer,
            "notes": raw.get("notes", ""), "changed": raw.get("changed", ""), "sources": sources,
            "checked_by": q.checked_by, "checked_at": q.checked_at,
            "problem": raw.get("problem", ""),
        })  # fmt: skip
    return rows


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args: Any, path: Path, data: Callable[[], bytes], lock: Lock) -> None:
        self.file, self.data, self.lock = path, data, lock
        super().__init__(*args)

    def _local(self) -> bool:
        """Refuse other sites that point a browser at this address."""
        port = self.connection.getsockname()[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (
            origin is None or origin.removeprefix("http://") in hosts
        )

    def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._local() or self.path != "/":
            return self._send(404, b"{}")
        self._send(200, self.data(), "text/html")

    def do_POST(self) -> None:
        kind = self.headers.get("Content-Type", "")
        size = int(self.headers.get("Content-Length") or 0)
        # Read it even when refusing. Windows drops the connection if any of it is left.
        body = self.rfile.read(min(size, 9000))
        if not self._local() or self.path != "/mark" or kind != "application/json" or size > 9000:
            return self._send(403, b'{"error": "Refused."}')
        try:
            sent = json.loads(body)
            with self.lock:
                row = mark(self.file, *(str(sent.get(k, "")) for k in
                                        ("id", "verdict", "name", "note")))  # fmt: skip
        except (FilingsError, ValueError) as error:
            return self._send(400, json.dumps({"error": str(error)}).encode())
        kept = {k: row.get(k) for k in ("id", "checked_by", "checked_at", "problem")}
        self._send(200, json.dumps(kept).encode())

    def log_message(self, format: str, *args: Any) -> None:
        pass


def make_server(conn: Conn, path: Path, port: int = PORT) -> ThreadingHTTPServer:
    rows = page_data(conn, path)

    def page() -> bytes:
        """Sources are read once. Decisions are read again, so a reload shows what is saved."""
        now = {r["id"]: r for r in read(path)}
        for row in rows:
            saved = now.get(row["id"], {})
            row.update({k: saved.get(k) for k in ("checked_by", "checked_at", "problem")})
        # "<" is escaped so that filing text can't close the script it sits in.
        data = json.dumps(rows, ensure_ascii=False).replace("<", "\\u003c")
        return PAGE.read_text(encoding="utf-8").replace("/*DATA*/[]", data).encode()

    handler = partial(Handler, path=path, data=page, lock=Lock())
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def serve(conn: Conn, path: Path) -> None:
    server = make_server(conn, path)
    conn.close()  # Everything is loaded. An idle connection would use up free database hours.
    print(f"Open http://localhost:{PORT} to check the questions. Ctrl+C stops it.", flush=True)
    server.serve_forever()
