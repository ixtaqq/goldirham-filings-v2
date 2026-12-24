"""Filing HTML to clean text, split into the form's own Items.

Each block becomes a line, and table cells are joined with ' | '. The lines that name a
table's periods ("Three Months Ended", "Jul 26, 2026 | Jul 27, 2025") repeat on many pages,
which makes them look like running headers. They are kept: without them nobody, person or
model, can tell which column is the quarter and which is the year to date.
"""

import re
from collections import Counter
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

from filings.edgar import Form

PARSER_VERSION = "v2.4"
WHOLE_DOCUMENT = "all"

BLOCK_TAGS = frozenset(
    "address article blockquote body br center dd div dl dt h1 h2 h3 h4 h5 h6 hr li ol p pre "
    "section table tbody thead tfoot tr ul".split()
)
CELL_TAGS = frozenset({"td", "th"})
SKIP_TAGS = frozenset({"script", "style", "head", "title", "ix:header", "noscript"})
CELL = "\x1f"
HIDDEN = re.compile(r"display\s*:\s*none", re.I)

SECTION_TITLES: dict[str, dict[str, str]] = {
    "10-K": {
        "1": "Business",
        "1A": "Risk factors",
        "1B": "Unresolved staff comments",
        "1C": "Cybersecurity",
        "2": "Properties",
        "3": "Legal proceedings",
        "4": "Mine safety disclosures",
        "5": "Market for common equity",
        "6": "Reserved",
        "7": "Management's discussion and analysis",
        "7A": "Market risk disclosures",
        "8": "Financial statements",
        "9": "Changes in accountants",
        "9A": "Controls and procedures",
        "9B": "Other information",
        "9C": "Foreign jurisdictions that prevent inspections",
        "10": "Directors and corporate governance",
        "11": "Executive compensation",
        "12": "Security ownership",
        "13": "Related transactions",
        "14": "Accountant fees",
        "15": "Exhibits and schedules",
        "16": "Summary",
    },
    "10-Q": {
        "I-1": "Financial statements",
        "I-2": "Management's discussion and analysis",
        "I-3": "Market risk disclosures",
        "I-4": "Controls and procedures",
        "II-1": "Legal proceedings",
        "II-1A": "Risk factors",
        "II-2": "Share sales and repurchases",
        "II-3": "Defaults",
        "II-4": "Mine safety disclosures",
        "II-5": "Other information",
        "II-6": "Exhibits",
    },
}
REQUIRED: dict[str, tuple[str, ...]] = {"10-K": ("1A", "7"), "10-Q": ("I-2",)}
# Sections of a 10-K and a 10-Q that cover the same ground.
SAME_TOPIC = {
    "risk factors": {"10-K": "1A", "10-Q": "II-1A"},
    "management discussion": {"10-K": "7", "10-Q": "I-2"},
    "financial statements": {"10-K": "8", "10-Q": "I-1"},
    "legal proceedings": {"10-K": "3", "10-Q": "II-1"},
    "market risk": {"10-K": "7A", "10-Q": "I-3"},
    "controls": {"10-K": "9A", "10-Q": "I-4"},
}
MIN_REAL_SECTION = 1000
MIN_STATEMENTS = 30_000
# Alone on its line. The contents list repeats it with a page number.
AUDITOR_REPORT = re.compile(
    r"^report of independent registered public accounting firm\s*$", re.I | re.M
)

# Intel's quarterly reports have no Item headings. They use these titles, in this order, and
# end their contents list with the name of an index that maps the titles to Items. Legal
# proceedings are a note to the statements there, so they stay in I-1.
INDEXED_10Q = re.compile(r"^Form 10-Q Cross-Reference Index \| \d+$", re.M)
OWN_HEADINGS: tuple[tuple[str, str], ...] = (
    ("I-1", r"Consolidated Condensed Statements of (?:Operations|Income)"),
    ("I-2", r"Management['’]s Discussion and Analysis"),
    ("II-1A", r"Risk Factors"),
    ("I-3", r"Quantitative and Qualitative Disclosures About Market Risk"),
    ("I-4", r"Controls and Procedures"),
    ("II-2", r"Issuer Purchases of Equity Securities"),
    ("II-5", r"Rule 10b5-1 Trading Arrangements"),
    ("II-6", r"Exhibits"),
)

# Its annual reports end their contents list the same way. The order of the parts changes from
# year to year, so each heading is found wherever it is. None: a title that only introduces
# the next heading. Legal proceedings are a note to the statements, so they stay in Item 8.
INDEXED_10K = re.compile(r"^Form 10-K Cross-Reference Index \| \d+$", re.M)
CONTENTS_LINE = re.compile(r"^([A-Z][^|\n]{4,95}?)(?: \| (\d{1,3}))?$")
ANNUAL_HEADINGS: tuple[tuple[str | None, str], ...] = (
    ("1", r"Availability of Company Information"),
    ("1", r"Our (?:Strategy|Business)"),
    ("1", r"Sales and Marketing"),
    ("7", r"Management['’]s Discussion and Analysis"),
    ("7", r"Critical Accounting Estimates"),
    (None, r"(?:Risk Factors and )?Other Key Information"),
    ("1A", r"Risk Factors"),
    ("7A", r"Quantitative and Qualitative Disclosures About Market Risk"),
    ("1C", r"Cybersecurity"),
    ("2", r"Properties"),
    ("5", r"Market for Our Common Stock"),
    ("9B", r"Rule 10b5-1 Trading Arrangements"),
    ("10", r"Information About Our Executive Officers"),
    ("9B", r"Disclosure Pursuant to Section 13\(r\) of the Securities Exchange Act of 1934"),
    ("8", r"Financial Statements and Supplemental Details"),
    ("9A", r"Controls and Procedures"),
    ("15", r"Exhibits"),
)
ANNUAL_REQUIRED = ("1", "1A", "5", "7", "7A", "8", "9A")
INDEX_ITEM = re.compile(r"^Item (\d{1,2}[A-C]?)\. \|")
INDEX_PAGES = re.compile(r"\bPages? ([\d, -]+)")
# The index leaves this one out.
NOT_IN_INDEX = "Rule 10b5-1 Trading Arrangements"

ITEM_LINE = re.compile(r"^item\s*(\d{1,2}[a-c]?)\s*(?:[.:\-–—|]|\s|$)", re.I)
PART_LINE = re.compile(r"^part\s+(i{1,2}|iv|iii)\b", re.I)
PAGE_NUMBER = re.compile(r"^(page\s*)?\d{1,3}$|^[ivx]{1,5}$", re.I)
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
PERIOD_HEADING = re.compile(
    rf"(?:months?|weeks?|quarters?|years?|periods?)\s+ended|{MONTH}\s+\d{{1,2}}\b"
    r"|^\W*(?:fiscal\s+)?(?:19|20)\d\d\b|\(?(?:un)?audited\)?|\bin (?:millions|thousands|billions)"
    r"|%\s*change|\bchange\b",
    re.I,
)


@dataclass(frozen=True)
class Section:
    item: str
    title: str
    text: str


@dataclass(frozen=True)
class Focus:
    """The filing's own fiscal year and period, from its cover page. NVIDIA's quarter ended
    July 26, 2026 is in fiscal 2027, so the calendar can't be used instead."""

    year: int | None
    period: str | None


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def fiscal_focus(html: str) -> Focus:
    year = _cover_tag(html, "DocumentFiscalYearFocus")
    period = _cover_tag(html, "DocumentFiscalPeriodFocus")
    return Focus(
        int(year) if year and year.isdigit() else None,
        period if period in ("FY", "Q1", "Q2", "Q3") else None,
    )


def _cover_tag(html: str, name: str) -> str | None:
    match = re.search(rf'name="dei:{name}"[^>]*>(.*?)</ix:nonNumeric>', html, re.I | re.S)
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else None


def html_to_text(html: str) -> str:
    tree = LexborHTMLParser(html)
    root = tree.body or tree.root
    if root is None:
        return ""
    pieces: list[str] = []
    _walk(root, pieces)
    lines = (_clean(line) for line in "".join(pieces).split("\n"))
    return "\n".join(_drop_running_headers([line for line in lines if line]))


def _walk(node: LexborNode, out: list[str]) -> None:
    for child in node.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            out.append((child.text_content or "").replace("\n", " "))
        elif tag in SKIP_TAGS or HIDDEN.search(child.attributes.get("style") or ""):
            continue
        elif tag in CELL_TAGS:
            out.append(CELL)
            _walk_cell(child, out)
        elif tag in BLOCK_TAGS:
            out.append("\n")
            _walk(child, out)
            out.append("\n")
        else:
            _walk(child, out)


def _walk_cell(cell: LexborNode, out: list[str]) -> None:
    """Keep a cell on its row's line, even when it wraps its text in divs."""
    inner: list[str] = []
    _walk(cell, inner)
    out.append("".join(inner).replace("\n", " ").replace(CELL, " "))


def _clean(line: str) -> str:
    cells = (" ".join(cell.split()) for cell in line.split(CELL))
    return " | ".join(cell for cell in cells if cell)


def _drop_running_headers(lines: list[str]) -> list[str]:
    counts = Counter(line for line in lines if len(line) < 100)
    repeated = {
        line
        for line, n in counts.items()
        if n >= 8 and not line.startswith(("$", "(")) and not PERIOD_HEADING.search(line)
    }
    return [line for line in lines if not PAGE_NUMBER.match(line) and line not in repeated]


@dataclass(frozen=True)
class _Heading:
    key: str
    start: int
    span: int


def split_sections(text: str, form: Form) -> list[Section]:
    """Split into Items. Every Item heading appears in the table of contents and again in
    the body, so each Item keeps the heading that owns the most text. When a section every
    filing must have is missing, the filing stays whole and says so."""
    titles = SECTION_TITLES[form]
    headings = _headings(text, form)
    start = _body_start(headings, next(iter(titles)))
    best: dict[str, _Heading] = {}
    for heading in headings:
        if heading.start < start or heading.key not in titles:
            continue
        if heading.key not in best or heading.span > best[heading.key].span:
            best[heading.key] = heading
    chosen = sorted(best.values(), key=lambda h: h.start)
    ends = [h.start for h in chosen[1:]] + [len(text)]
    sections = [
        Section(h.key, titles[h.key], text[h.start : end].rstrip())
        for h, end in zip(chosen, ends, strict=False)
    ]
    if form == "10-K":
        sections = _with_statements(sections)
    if _complete(sections, form):
        return sections
    own = _split_by_own_headings if form == "10-Q" else _split_annual_by_own_headings
    if _complete(sections := own(text), form):
        return sections
    return [Section(WHOLE_DOCUMENT, "Whole filing", text)] if text else []


def _complete(sections: list[Section], form: Form) -> bool:
    real = {s.item for s in sections if len(s.text) >= MIN_REAL_SECTION}
    return all(item in real for item in REQUIRED[form])


def _split_by_own_headings(text: str) -> list[Section]:
    """Split a quarterly report that names its parts instead of numbering them. Each title is
    looked for after the one before it, alone on its line, so contents lines don't match."""
    index = INDEXED_10Q.search(text)
    if index is None:
        return []
    found: list[tuple[str, int]] = []
    position = index.end()
    for item, title in OWN_HEADINGS:
        if match := re.compile(rf"^{title}$", re.M).search(text, position):
            found.append((item, match.start()))
            position = match.end()
    ends = [start for _, start in found[1:]] + [len(text)]
    titles = SECTION_TITLES["10-Q"]
    return [
        Section(item, titles[item], text[start:end].rstrip())
        for (item, start), end in zip(found, ends, strict=False)
    ]


def _split_annual_by_own_headings(text: str) -> list[Section]:
    """Split an annual report that names its parts and says in an index which Items they are.

    Nothing is guessed. Every heading in the contents list must belong to an Item whose pages
    in the index include it, and appear in the body once, in the listed order. One heading
    out of place leaves the whole report in one piece."""
    index = INDEXED_10K.search(text)
    if index is None:
        return []
    listed: list[tuple[str, int | None]] = []
    for line in reversed(text[: index.start()].rstrip("\n").split("\n")):
        match = CONTENTS_LINE.match(line)
        if match is None or (match[2] is None and _annual_item(match[1]) == ""):
            break
        listed.insert(0, (match[1], int(match[2]) if match[2] else None))
    pages = _index_pages(text)
    starts: list[tuple[str | None, int]] = []
    item: str | None = ""  # before the first Item there is a cover and a warning about forecasts
    position = index.end()
    for title, page in listed:
        known = _annual_item(title)
        if known != "":
            found = [
                m.start() for m in re.finditer(rf"^{re.escape(title)}$", text[position:], re.M)
            ]
            if len(found) != 1 and known is not None:
                return []
            if found:
                position += found[0]
                starts.append((known, position))
                position += len(title)
            item = known
        misplaced = item and page and page not in pages.get(item, ())
        if misplaced and title != NOT_IN_INDEX:
            return []
    return _joined(text, starts)


def _annual_item(title: str) -> str | None:
    """The Item a heading starts, or "" for one that is inside the part before it."""
    return next((i for i, p in ANNUAL_HEADINGS if re.fullmatch(p, title)), "")


def _index_pages(text: str) -> dict[str, set[int]]:
    """The pages the filing's own index gives each Item: {"7A": {47, 48}}."""
    start = text.rfind("\nForm 10-K Cross-Reference Index\n")
    pages: dict[str, set[int]] = {}
    item = ""
    for line in text[start:].split("\n") if start >= 0 else ():
        if match := INDEX_ITEM.match(line):
            item = match[1]
        elif line.startswith("Part "):
            item = ""
        if item and (given := INDEX_PAGES.search(line)):
            for span in given[1].split(","):
                first, _, last = span.strip().partition("-")
                if first.isdigit():
                    pages.setdefault(item, set()).update(
                        range(int(first), int(last if last.isdigit() else first) + 1)
                    )
    return pages


def _joined(text: str, starts: list[tuple[str | None, int]]) -> list[Section]:
    """One section per Item. An Item printed in two places keeps both, in reading order."""
    titles = SECTION_TITLES["10-K"]
    held: dict[str, list[str]] = {}
    begin: int | None = None  # where a title that only introduces the next heading sits
    for n, (item, start) in enumerate(starts):
        if item is None:
            begin = start
            continue
        ends = starts[n + 1][1] if n + 1 < len(starts) else len(text)
        held.setdefault(item, []).append(text[start if begin is None else begin : ends].rstrip())
        begin = None
    if any(item not in held for item in ANNUAL_REQUIRED):
        return []
    return [Section(i, titles[i], "\n".join(held[i])) for i in titles if i in held]


def _with_statements(sections: list[Section]) -> list[Section]:
    """Some filings only point to the statements in Item 8 and print them after the last
    Item. Move them to Item 8, so their notes aren't cited as exhibits or a summary."""
    at = {s.item: n for n, s in enumerate(sections)}
    if "8" not in at or len(sections[at["8"]].text) >= MIN_REAL_SECTION:
        return sections
    stub = sections[at["8"]]
    for item in ("15", "16"):
        if item not in at:
            continue
        held = sections[at[item]]
        found = AUDITOR_REPORT.search(held.text)
        if found and len(held.text) - found.start() >= MIN_STATEMENTS:
            moved = list(sections)
            moved[at["8"]] = Section("8", stub.title, f"{stub.text}\n{held.text[found.start() :]}")
            moved[at[item]] = Section(item, held.title, held.text[: found.start()].rstrip())
            return moved
    return sections


def _headings(text: str, form: Form) -> list[_Heading]:
    found: list[tuple[str, int]] = []
    part = "I"
    offset = 0
    for line in text.split("\n"):
        if len(line) <= 160:
            first = line.split(" | ")[0]
            if match := PART_LINE.match(first):
                part = match.group(1).upper()
            if match := ITEM_LINE.match(first) or ITEM_LINE.match(line.replace(" | ", " ")):
                item = match.group(1).upper()
                found.append((f"{part}-{item}" if form == "10-Q" else item, offset))
        offset += len(line) + 1
    ends = [start for _, start in found[1:]] + [len(text)]
    return [_Heading(k, s, e - s) for (k, s), e in zip(found, ends, strict=False)]


def _body_start(headings: list[_Heading], first_item: str) -> int:
    firsts = [h for h in headings if h.key == first_item]
    for heading in firsts:
        if heading.span >= MIN_REAL_SECTION:
            return heading.start
    return max(firsts, key=lambda h: h.span).start if firsts else 0


def section_in(topic_or_item: str, form: str) -> str | None:
    """The id of a section in a filing of this form. '1A' in a 10-Q is 'II-1A'."""
    wanted = topic_or_item.strip()
    if wanted.upper() in SECTION_TITLES[form]:
        return wanted.upper()
    for item, title in SECTION_TITLES[form].items():
        if wanted.lower() == title.lower():
            return item
    for topic, items in SAME_TOPIC.items():
        if wanted.lower() == topic or wanted.upper() in items.values():
            return items[form]
    return None
