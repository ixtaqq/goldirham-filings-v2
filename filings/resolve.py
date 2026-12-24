"""Work out what a question is about before any search: companies, filings, sections.

Pure functions over the list of indexed filings. When the question names a period nobody
filed a report for, that is the answer, and no search or model call follows.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from filings.companies import BY_TICKER, COMPANIES, GROUPS
from filings.facts import BALANCES, CONCEPT_WORDS, PLAIN_WORDS, Length, name_concept
from filings.parse import SAME_TOPIC

Kind = Literal["figure", "text", "comparison", "cross-company"]
Status = Literal["ok", "needs_company", "not_filed"]

ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4}
COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# Table headings shorten months: "Jul 27, 2025".
SHORT_MONTHS = r"(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\b\.?"
DATE = rf"\b(?:{MONTHS}|{SHORT_MONTHS})\s+\d{{1,2}},?\s+\d{{4}}"

QUARTER = re.compile(
    r"\b(?:(first|second|third|fourth)[- ]quarter|q([1-4])|([1-4])q)\b"
    r"(?:\s*(?:of|for|in))?(?:\s+the)?\s*(?:fiscal(?:\s+year)?|calendar|fy)?\s*'?(20\d\d|\d\d)\b",
    re.I,
)
QUARTER_NO_YEAR = re.compile(r"\b(?:(first|second|third|fourth)[- ]quarter|q([1-4]))\b", re.I)
ENDED = re.compile(rf"\b(?:quarter|period|year|months)\s+end(?:ed|ing)\s+(?:on\s+)?({DATE})", re.I)
# "As of July 26, 2026" picks a filing only when that day ends its period.
AS_OF = re.compile(rf"\b(?:as\s+of|at)\s+({DATE})", re.I)
MONTH_QUARTER = re.compile(
    rf"\b(?:quarter\s+end(?:ed|ing)\s+(?:in\s+)?({MONTHS})\s+(\d{{4}})"
    rf"|({MONTHS})\s+(\d{{4}})\s+quarter)\b",
    re.I,
)
FISCAL_YEAR = re.compile(r"\b(?:fiscal(?:\s+year)?|fy)\s*'?(20\d\d|\d\d)\b", re.I)
# "Revenue in 2025", with no "fiscal". Only figures are read this way.
BARE_YEAR = re.compile(
    r"\b(?:in|for|during|of|from|to|and|between|versus|vs\.?|than|year|calendar)\s+(20\d\d)\b",
    re.I,
)
FORM = re.compile(r"\b(10-?[KQ])s?\b|\b(annual|quarterly)\s+(?:reports?|filings?)\b", re.I)
LATEST = re.compile(
    r"\b(?:most\s+recent|latest|newest|last|past)\s+(?:(two|three|four|five|six|[2-6])\s+)?"
    r"(?:fiscal\s+)?(?:(10-?[KQ])s?\b|(quarter|quarterly|annual|year|filings?|reports?)\w*)",
    re.I,
)
SINCE_LAST_YEAR = re.compile(
    r"\bsince\s+(?:last\s+year|the\s+(?:prior|previous)\s+(?:year|10-?K))"
    r"|\b(?:year[- ]over[- ]year|from\s+(?:last|the\s+(?:prior|previous))\s+year)\b",
    re.I,
)
SINCE_LAST_QUARTER = re.compile(
    r"\b(?:since|from|than|versus|vs\.?|compared\s+(?:to|with))\s+(?:last|the\s+(?:last|prior|previous))"
    r"\s+(?:quarter|10-?Q|quarterly\s+report)\b|\bquarter[- ]over[- ]quarter\b",
    re.I,
)
WHAT_CHANGED = re.compile(
    r"\bwhat(?:['\u2019]s|\s+is|\s+has|\s+have)?\s+(?:chang|new|differ)", re.I
)
CHANGE = re.compile(
    r"\bchang(?:e|ed|es|ing)\b|\bcompar(?:e|ed|es|ison)\b|\bdiffer\w*\b|\bversus\b|\bvs\.?(?!\w)"
    r"|\bnew(?:ly added)?\s+(?:in|to|risks?)\b|\badded\b|\bremoved\b|\bno longer\b",
    re.I,
)
ASKS_FIGURE = re.compile(
    r"\bhow\s+(?:much|many)\b|\bwhat\s+(?:was|were|is|did)\b.*\b(?:revenue|sales|loss|income|"
    r"profit|margin|spend(?:ing)?|cost|expenses?|cash|earnings|expenditures?|headcount|eps)\b",
    re.I,
)
LENGTHS: tuple[tuple[str, Length], ...] = (
    (r"nine[- ]months?", "nine months"),
    (r"six[- ]months?|first half", "half"),
    (r"full[- ]year|annual(?!\s+report)|for the year|fiscal year ended", "year"),
    (r"quarter", "quarter"),
)
TOPIC_WORDS: tuple[tuple[str, str], ...] = (
    (r"risk factors?|new risks?", "risk factors"),
    (r"MD&A|management'?s discussion", "management discussion"),
    (r"legal proceedings|lawsuits?", "legal proceedings"),
    (r"market risk disclosures?|quantitative and qualitative", "market risk"),
)


@dataclass(frozen=True)
class Filing:
    accession: str
    ticker: str
    form: str
    period_end: date
    filed_at: date
    fiscal_year: int | None
    fiscal_period: str | None

    @property
    def label(self) -> str:
        """'NVIDIA 10-Q for the quarter ended July 26, 2026'"""
        end = f"{self.period_end:%B} {self.period_end.day}, {self.period_end.year}"
        kind = "year" if self.form == "10-K" else "quarter"
        return f"{BY_TICKER[self.ticker].name} {self.form} for the {kind} ended {end}"


@dataclass
class Scope:
    status: Status = "ok"
    message: str = ""
    tickers: list[str] = field(default_factory=list)
    filings: list[Filing] = field(default_factory=list)
    narrowed: bool = False
    topics: list[str] = field(default_factory=list)
    kind: Kind = "text"
    concept: str | None = None
    length: Length | None = None
    nearest: list[Filing] = field(default_factory=list)
    note: str = ""  # which filings were chosen, when that isn't what the words suggest
    sections: list[str] = field(default_factory=list)  # asked for by name, so never widened

    @property
    def accessions(self) -> list[str]:
        return [f.accession for f in self.filings]

    @property
    def label(self) -> str:
        if self.narrowed and self.filings:
            shown = "; ".join(f.label for f in self.filings[:3])
            extra = len(self.filings) - 3
            return shown + (f"; and {extra} more" if extra > 0 else "")
        return ", ".join(BY_TICKER[t].name for t in self.tickers) + ": all indexed filings"


def find_companies(question: str) -> list[str]:
    """Tickers in the order the question names them."""
    found: dict[str, int] = {}
    for company in COMPANIES:
        # A ticker counts only in capitals, so "mu" or "on" in a sentence is left alone.
        for name in company.names:
            match = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", question)
            if match and match.start() < found.get(company.ticker, len(question) + 1):
                found[company.ticker] = match.start()
    if found:
        return sorted(found, key=lambda t: found[t])
    for pattern, tickers in GROUPS.items():
        if re.search(pattern, question, re.I):
            return list(tickers)
    return []


@dataclass(frozen=True)
class _Ref:
    """One mention of a period: every set field must match."""

    form: str | None = None
    fiscal_year: int | None = None
    quarter: int | None = None
    ended: date | None = None
    month: tuple[int, int] | None = None
    latest: int = 0

    def matches(self, filing: Filing) -> bool:
        if self.form and filing.form != self.form:
            return False
        if self.fiscal_year and (filing.fiscal_year or filing.period_end.year) != self.fiscal_year:
            return False
        if self.quarter and filing.fiscal_period != f"Q{self.quarter}":
            return False
        if self.ended and abs((filing.period_end - self.ended).days) > 7:
            return False
        return not self.month or (filing.period_end.year, filing.period_end.month) == self.month


def _year(text: str) -> int:
    return int(text) if len(text) == 4 else 2000 + int(text)


def _form(text: str | None) -> str | None:
    if not text:
        return None
    lowered = text.lower().replace("-", "")
    if lowered in ("10k", "annual", "year"):
        return "10-K"
    if lowered in ("10q", "quarterly", "quarter"):
        return "10-Q"
    return None


def _parse_date(text: str) -> date | None:
    """Read "July 26, 2026" or "Jul. 26, 2026"."""
    found = re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", text.strip())
    if not found:
        return None
    try:
        return datetime.strptime(" ".join(found.groups()), "%b %d %Y").date()
    except ValueError:
        return None


def find_periods(question: str) -> list[_Ref]:
    refs: list[_Ref] = []
    rest = question

    def take(match: re.Match[str]) -> None:
        nonlocal rest
        rest = rest[: match.start()] + " " * (match.end() - match.start()) + rest[match.end() :]

    for match in ENDED.finditer(question):
        ended = _parse_date(match[1])
        if ended:
            refs.append(_Ref(ended=ended))
            take(match)
    for match in MONTH_QUARTER.finditer(question):
        month, year = match[1] or match[3], match[2] or match[4]
        number = MONTHS.split("|").index(month.capitalize()) + 1
        refs.append(_Ref(month=(int(year), number)))
        take(match)
    for match in QUARTER.finditer(question):
        quarter = ORDINALS.get((match[1] or "").lower()) or int(match[2] or match[3])
        refs.append(_Ref(fiscal_year=_year(match[4]), quarter=quarter))
        take(match)
    for match in LATEST.finditer(rest):
        word = match[2] or match[3]
        count = COUNTS.get((match[1] or "").lower()) or int(match[1] or 1)
        year = FISCAL_YEAR.search(match[0])
        if not year:
            refs.append(_Ref(form=_form(word), latest=count))
            take(match)
    # "its fiscal 2025 and fiscal 2026 10-Ks": every year named before a form takes it.
    for match in FISCAL_YEAR.finditer(rest):
        form = FORM.search(rest, match.end())
        gap = rest[match.end() : form.start()] if form else ""
        joined = form and re.fullmatch(
            r"[\s,']*(?:(?:and|or|vs\.?|versus|to)?\s*(?:its\s+)?(?:fiscal(?:\s+year)?|fy)?\s*"
            r"'?(?:20)?\d\d\s*)?",
            gap, re.I,
        )  # fmt: skip
        named = _form(form[1] or form[2]) if form and joined else "10-K"
        refs.append(_Ref(form=named, fiscal_year=_year(match[1])))
    return refs


def resolve(
    question: str,
    filings: Sequence[Filing],
    concept: str | None = None,
    tickers: Sequence[str] = (),
) -> Scope:
    """`filings` is everything indexed, newest first for each company. `concept` is the figure
    asked for, when that took knowing a part's name ("How much did Reality Labs lose?").
    `tickers` says whose filings to use, whichever companies the question names."""
    scope = Scope(tickers=list(tickers) or find_companies(question))
    scope.concept = concept or name_concept(question)
    scope.topics = [t for pattern, t in TOPIC_WORDS if re.search(rf"\b(?:{pattern})\b", question,
                                                                re.I)]  # fmt: skip
    scope.length = next((n for p, n in LENGTHS if re.search(rf"\b(?:{p})\b", question, re.I)), None)
    if scope.length is None and (QUARTER.search(question) or QUARTER_NO_YEAR.search(question)):
        scope.length = "quarter"  # "in Q3 2026"
    if not scope.tickers:
        scope.status = "needs_company"
        names = ", ".join(c.name for c in COMPANIES)
        scope.message = f"Which company do you mean? The index covers {names}."
        return scope
    mine = sorted(
        (f for f in filings if f.ticker in scope.tickers), key=lambda f: f.period_end, reverse=True
    )
    by_company = {t: [f for f in mine if f.ticker == t] for t in scope.tickers}
    wants_change = bool(CHANGE.search(question))
    # "Since last year" compares two reports. "Last year" alone names one.
    since = SINCE_LAST_YEAR.search(question)
    # Take the phrase out first, or "last quarter" would also be read as the newest quarter.
    since_quarter = None if since else SINCE_LAST_QUARTER.search(question)
    refs = find_periods(SINCE_LAST_QUARTER.sub(" ", SINCE_LAST_YEAR.sub(" ", question)))

    for match in AS_OF.finditer(question):
        day = _parse_date(match[1])
        if day and any(f.period_end == day for f in mine):
            refs.append(_Ref(ended=day))

    if not refs and not since and not since_quarter:
        refs = _fiscal_years(question, scope, by_company)

    fourth = next((r for r in refs if r.quarter == 4), None)
    if fourth is None and (loose := QUARTER_NO_YEAR.search(question)) and not refs:
        number = ORDINALS.get((loose[1] or "").lower()) or int(loose[2])
        ref = _Ref(quarter=number, latest=1)
        refs, fourth = [ref], (ref if number == 4 else None)
    if fourth is not None:
        return _fourth_quarter(question, scope, by_company, fourth)

    if not refs and since and (wants_change or scope.topics):
        refs = [_Ref(form="10-K", latest=2)]
    elif since_quarter and refs in ([], [_Ref(form="10-Q", latest=1)], [_Ref(latest=1)]):
        refs = [_Ref(form="10-Q", latest=2)]
    elif (
        len(refs) == 1
        and refs[0] in (_Ref(form="10-Q", latest=1), _Ref(form="10-K", latest=1))
        and WHAT_CHANGED.search(question)
        and not scope.concept
        and len(scope.tickers) == 1
    ):
        # "What changed in its latest 10-Q?" needs the one before it as well.
        refs = [_Ref(form=refs[0].form, latest=2)]
    elif not refs and wants_change and scope.topics and len(scope.tickers) == 1:
        refs = [_Ref(form="10-K", latest=2)]
    if not refs and (form := FORM.search(question)):
        # "Does its 10-K mention...": the newest one, which is what people mean.
        refs = [_Ref(form=_form(form[1] or form[2]), latest=1)]

    chosen: dict[str, Filing] = {}
    unmatched = False
    # Nobody files a 10-Q for the last quarter of a year. The 10-K takes its place, unless the
    # question asks for 10-Qs.
    any_form = since_quarter and refs == [_Ref(form="10-Q", latest=2)] and not FORM.search(question)
    for ref in refs:
        hit = False
        for company_filings in by_company.values():
            matching = [f for f in company_filings if ref.matches(f)]
            if any_form and [f.form for f in company_filings[:2]] == ["10-K", "10-Q"]:
                matching = _around_a_year_end(question, scope, company_filings, matching)
            for filing in matching[: ref.latest] if ref.latest else matching:
                chosen[filing.accession] = filing
                hit = True
        unmatched = unmatched or not hit
    if refs and (not chosen or (unmatched and not wants_change and len(refs) == 1)):
        return _not_filed(scope, mine)
    if refs == [_Ref(form="10-K", latest=2)] and len(chosen) == 1 and len(scope.tickers) == 1:
        # Only one annual report is indexed, so compare it with the newest quarterly one.
        annual = next(iter(chosen.values()))
        if mine[0].period_end > annual.period_end:
            chosen[mine[0].accession] = mine[0]
    scope.narrowed = bool(chosen)
    scope.filings = sorted(chosen.values(), key=lambda f: f.period_end) if chosen else mine
    per_company = max((sum(f.ticker == t for f in chosen.values()) for t in scope.tickers),
                      default=0)  # fmt: skip
    if len(scope.tickers) > 1:
        scope.kind = "cross-company"
    elif per_company > 1:
        scope.kind = "comparison"
    elif scope.concept and not scope.topics:
        scope.kind = "figure"
    if scope.kind == "figure" and not scope.narrowed:
        # "What was AMD's revenue?" means the newest report.
        newest = [f for f in mine if scope.length != "year" or f.form == "10-K"][:1]
        scope.filings, scope.narrowed = newest, bool(newest)
    return scope


def _fiscal_years(question: str, scope: Scope, by_company: dict[str, list[Filing]]) -> list[_Ref]:
    """Annual reports for "revenue in 2025". A year without one, such as "debt due in 2027",
    counts only when the question asks for nothing but that year's figure."""
    years = [int(y) for y in BARE_YEAR.findall(question)]
    if not years or not scope.concept or scope.topics or scope.length not in (None, "year"):
        return []
    refs = [_Ref(form="10-K", fiscal_year=y) for y in years]
    held = [f for mine in by_company.values() for f in mine if any(r.matches(f) for r in refs)]
    if len(held) < len(refs) * len(by_company) and unexplained(
        BARE_YEAR.sub(" ", question), scope.concept
    ):
        return []
    # A year that doesn't end near December isn't the year most people have in mind.
    for filing in held:
        year, end = filing.fiscal_year or filing.period_end.year, filing.period_end
        if end.month == 12 or (end.month == 1 and end.day <= 7):
            continue
        name = BY_TICKER[filing.ticker].name
        note = f"{name}'s fiscal {year} ended {end:%B} {end.day}, {end.year}."
        if end.month < 6:
            note += f" Most of calendar {year} is in its fiscal {year + 1}."
        scope.note = f"{scope.note} {note}".strip()
    return refs


def _around_a_year_end(
    question: str, scope: Scope, mine: list[Filing], quarters: list[Filing]
) -> list[Filing]:
    """What "since last quarter" compares when a company's newest filing is its 10-K."""
    name = BY_TICKER[mine[0].ticker].name
    owner = f"{name}'" if name.endswith("s") else f"{name}'s"
    asked = {name_concept(question, [pair]) for pair in (*CONCEPT_WORDS, *PLAIN_WORDS)}
    if (asked | {scope.concept}) - {None} - BALANCES and not scope.topics:
        note = (
            f"{owner} newest report is its 10-K, which gives no separate figure for the last"
            " quarter of the year. This compares the two quarters before that."
        )
    else:
        note = f"{owner} newest report is its 10-K, so this compares it with the 10-Q before it."
        quarters = mine[:2]
    scope.note = f"{scope.note} {note}".strip()
    return quarters


def _not_filed(scope: Scope, mine: list[Filing]) -> Scope:
    names = " or ".join(BY_TICKER[t].name for t in scope.tickers)
    scope.status = "not_filed"
    scope.nearest = mine[:3]
    scope.message = f"The index has no {names} filing for that period."
    if mine:
        scope.message += f" The newest is the {mine[0].label}."
    return scope


def _fourth_quarter(
    question: str, scope: Scope, by_company: dict[str, list[Filing]], ref: _Ref
) -> Scope:
    """Companies file a 10-K for the year and nothing separate for its last quarter."""
    annual = [
        f
        for company_filings in by_company.values()
        for f in [
            f for f in company_filings
            if f.form == "10-K" and (not ref.fiscal_year or f.fiscal_year == ref.fiscal_year)
        ][:1]
    ]  # fmt: skip
    names = " or ".join(BY_TICKER[t].name for t in scope.tickers)
    if annual and not (scope.concept or ASKS_FIGURE.search(question)):
        scope.filings, scope.narrowed = annual, True
        return scope
    scope.status = "not_filed"
    scope.nearest = annual or [f for fs in by_company.values() for f in fs[:1]]
    scope.message = (
        "Companies report their fourth quarter inside the annual 10-K and don't file separate"
        " figures for it."
    )
    if annual:
        scope.message += f" The full year is in the {annual[0].label}."
    else:
        year = f" for fiscal {ref.fiscal_year}" if ref.fiscal_year else ""
        scope.message += f" {names} has no annual report{year} in the index yet."
    return scope


# --- plain figure questions ---------------------------------------------------------------

FILLER = re.compile(
    r"\b(?:what|which|how|much|many|was|were|is|are|did|does|do|has|have|had|the|a|an|its|their|"
    r"it|they|in|of|for|on|at|to|and|by|per|from|according|reported?|reports|total|company|"
    r"company's|earn(?:ed)?|make|made|generate[ds]?|spen[dt]|post(?:ed)?|record(?:ed)?|tell|me|"
    r"show|give|please|filings?|figures?|full|year|years|quarter|quarterly|annual|fiscal|"
    r"latest|most|recent|last|newest|ended|ending|nine|six|three|months?|s|be|so|"
    r"that|this|as|during|hold|held|consolidated|said|say|state[sd]?|exactly)\b",
    re.I,
)


GROWTH = re.compile(
    r"\b(?:gr[eo]w|grown|growth|increased?|decreased?|declined?|rise|rose|fall|fell|chang(?:e|ed))\b"
    r"|\byear[- ]over[- ]year\b|\bfrom (?:a|the) year (?:ago|earlier|before)\b"
    r"|\b(?:go(?:es|ne)?|went) (?:up|down)\b"
    r"|\bcompared? (?:with|to) (?:a|the) year (?:ago|earlier|before)\b",
    re.I,
)
SHARE_OF_CHANGE = re.compile(r"\b(?:percent(?:age)?|fast)\b|%", re.I)


def is_plain_figure(question: str, scope: Scope) -> bool:
    """True when the question asks for one reported figure and nothing more, so the reported
    number answers it without a model. 'Data Center revenue' leaves words over, so it isn't."""
    if scope.kind != "figure" or scope.status != "ok" or not scope.concept:
        return False
    if len(scope.filings) != 1:
        return False
    filing = scope.filings[0]
    end = filing.period_end
    dated = AS_OF.sub(lambda m: " " if _parse_date(m[1]) == end else m[0], question)
    if filing.form == "10-K":
        year = filing.fiscal_year or end.year
        dated = BARE_YEAR.sub(lambda m: " " if int(m[1]) == year else m[0], dated)
    return not unexplained(dated, scope.concept)


def plain_figure(question: str, filings: Sequence[Filing]) -> Scope | None:
    """What a plain question is about, trying the names filings use before everyday words."""
    for words in (CONCEPT_WORDS, PLAIN_WORDS):
        if name := name_concept(question, words):
            scope = resolve(question, filings, name)
            if is_plain_figure(question, scope):
                return scope
    return None


def unexplained(text: str, name: str) -> str:
    """What is left once the figure's name, companies, periods and small words are taken out."""
    rest = GROWTH.sub(" ", text)
    if rest != text:
        rest = SHARE_OF_CHANGE.sub(" ", rest)  # a change is always given as a percentage too
    for company in COMPANIES:
        # A part's name stays in, so it counts as a word the company's total doesn't explain.
        for alias in (*company.aliases, company.ticker):
            rest = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", " ", rest)
    named = "|".join(p for p, n in (*PLAIN_WORDS, *CONCEPT_WORDS) if n == name)
    # The name goes first, while its commas and "and" are still there.
    rest = re.sub(rf"\b(?:{named})(?!\w)", " ", rest, flags=re.I)
    for pattern in (ENDED, MONTH_QUARTER, QUARTER, QUARTER_NO_YEAR, FISCAL_YEAR, FORM):
        rest = pattern.sub(" ", rest)
    rest = FILLER.sub(" ", rest)
    return " ".join(re.findall(r"\w+", rest))


# Words left hanging once a filing's name is taken out, as in "in its 10-Q for the quarter ...".
LEFT_HANGING = re.compile(
    r"(?:\b(?:in|per|for|from|of|and|between|on|by|based|according to|its|their|the)\b\s*)+"
    r"(?=\s*(?:[,?.;)]|$))",
    re.I,
)


def without_filing(question: str) -> str:
    """The question without the words that only pick a filing, which the scope has already used.
    In a vector they blur what the question is about."""
    rest = question
    for pattern in (ENDED, MONTH_QUARTER, QUARTER, LATEST, FISCAL_YEAR, FORM):
        rest = pattern.sub(" ", rest)
    rest = re.sub(r"\(\s*\)", " ", LEFT_HANGING.sub("", rest))
    rest = re.sub(r"\s+([,?.;)])", r"\1", " ".join(rest.split()))
    rest = re.sub(r",(?=[,?.;])", "", rest)
    return rest if len(re.findall(r"[a-z]{4,}", rest, re.I)) >= 2 else question


def topic_text(question: str) -> str:
    """What the question is about, without the words that only name companies and filings.
    Those words pull each side of a comparison toward passages that mention the period."""
    rest = question
    for pattern in (ENDED, MONTH_QUARTER, QUARTER, LATEST, FISCAL_YEAR, FORM):
        rest = pattern.sub(" ", rest)
    rest = re.sub(
        r"\bhow (?:did|has|have|does|do)\b|\bchang\w+\b|\bcompar\w+\b|\bbetween\b|\bsince\b"
        r"|\bdiffer\w*\b|\bwhat\b|\bdescri(?:be|bes|bed|ption)\b|\bdisclos\w+\b",
        " ", rest, flags=re.I,
    )  # fmt: skip
    rest = " ".join(rest.split())
    return rest if len(re.findall(r"[a-z]{4,}", rest, re.I)) >= 2 else question


def sections_for(topics: Sequence[str]) -> list[str]:
    """Section ids in both forms, plus the whole-filing id used when a filing has no Items."""
    ids = [item for topic in topics for item in SAME_TOPIC[topic].values()]
    return [*ids, "all"] if ids else []
