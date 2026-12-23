"""Check a drafted claim against its evidence. Code only, no model.

Passing means the quote is real, and the numbers, period and company in the sentence match
it. It doesn't prove the sentence follows from the quote; people measure that separately.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from filings.companies import COMPANIES
from filings.facts import Fact, Length
from filings.resolve import CHANGE, DATE, FISCAL_YEAR, LENGTHS, QUARTER, _parse_date, _year
from filings.search import Passage

REFERENCE = re.compile(r"\{\{\s*([FC]\d+)\s*\}\}")
MIN_QUOTE = 12
SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
NUMBER = re.compile(
    r"(?<![\w.,])([$€£])?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(%|percent\b|percentage points?\b|thousand\b|million\b|billion\b|trillion\b))?"
    r"(?![\w])",
    re.I,
)
NOT_FIGURES = re.compile(
    rf"{DATE}|\b10-?[KQ]\b|\bitems?\s+\d+[a-c]?\b|\bpart\s+[iv]+\b|\bq[1-4]\b"
    r"|\b(?:fiscal(?:\s+years?)?|fy|calendar|year|in|since|by|through|during|from|to|and|of)\s+"
    r"(?:19|20)\d\d\b|\b(?:19|20)\d\d\b(?!\s*(?:%|percent|million|billion|employees|units))",
    re.I,
)
SAYS_CHANGE = re.compile(
    r"\b(?:increas|decreas|grew|grow|rose|declin|fell|higher|lower|compared|up|down|more than"
    r"|expand|reduc|doubl|tripl)\w*",
    re.I,
)


@dataclass(frozen=True)
class Quote:
    passage_id: str
    text: str


@dataclass(frozen=True)
class Claim:
    text: str
    quotes: tuple[Quote, ...] = ()
    references: tuple[str, ...] = ()


@dataclass(frozen=True)
class Located:
    """A quote found in its passage. Offsets are into the filing section."""

    passage_id: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Checked:
    problems: tuple[str, ...]
    located: tuple[Located, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


@dataclass(frozen=True)
class Evidence:
    """Everything supplied for one question. `references` maps F1, C1... to their facts."""

    passages: dict[str, Passage]
    references: dict[str, tuple[Fact, ...]]
    filing_facts: tuple[Fact, ...] = ()
    length: Length | None = None
    compares_filings: bool = False
    accessions: frozenset[str] = frozenset()
    # Passages the comparison engine found in one filing and looked for in the other.
    one_sided: frozenset[str] = frozenset()
    # Whether a cited figure may be typed out. Our own model must use its reference instead.
    typed_figures: bool = False


def _flatten(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace and straighten quote marks, remembering original positions."""
    straight = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'}
    out: list[str] = []
    where: list[int] = []
    for i, char in enumerate(text):
        if char.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                where.append(i)
            continue
        out.append(straight.get(char, char))
        where.append(i)
    return "".join(out), where


def find_quote(quote: str, text: str) -> tuple[int, int] | None:
    """Where the quote sits in the text, ignoring only whitespace and curly quote marks."""
    needle = _flatten(quote)[0].strip()
    if not needle:
        return None
    haystack, where = _flatten(text)
    at = haystack.find(needle)
    if at < 0:
        return None
    return where[at], where[at + len(needle) - 1] + 1


@dataclass(frozen=True)
class Figure:
    value: Decimal
    unit: str  # "", "%", "thousand", "million", ...
    money: bool
    places: int

    @property
    def full(self) -> Decimal:
        return self.value * SCALES.get(self.unit, 1)


def figures(text: str) -> list[Figure]:
    """Numbers that state an amount. Dates, years, form names and Item numbers aren't."""
    text = REFERENCE.sub(" ", text)
    text = NOT_FIGURES.sub(lambda m: " " * len(m[0]), text)
    found = []
    for match in NUMBER.finditer(text):
        unit = (match[3] or "").lower()
        if unit.startswith("percent"):
            unit = "%"
        digits = match[2].replace(",", "")
        places = len(digits.partition(".")[2])
        found.append(Figure(Decimal(digits), unit, bool(match[1]), places))
    return found


def table_scale(passage: Passage) -> str:
    """'million' when the table says its figures are in millions."""
    stated = " ".join([*passage.table_headings, passage.text])
    match = re.search(r"\bin (thousand|million|billion)s\b", stated, re.I)
    return match[1].lower() if match else ""


def check(claim: Claim, evidence: Evidence) -> Checked:
    problems: list[str] = []
    located: list[Located] = []
    used = set(claim.references) | set(REFERENCE.findall(claim.text))
    for reference in sorted(used - evidence.references.keys()):
        problems.append(f"{reference} isn't one of the supplied figures.")
    facts = [f for r in sorted(used) for f in evidence.references.get(r, ())]
    passages: list[Passage] = []
    for quote in claim.quotes:
        passage = evidence.passages.get(quote.passage_id)
        if passage is None:
            problems.append(f"{quote.passage_id} isn't one of the supplied passages.")
            continue
        span = find_quote(quote.text, passage.text)
        if span is None:
            problems.append(f"The quote from {quote.passage_id} isn't in that passage.")
            continue
        if len(quote.text.strip()) < MIN_QUOTE:
            problems.append(f"The quote from {quote.passage_id} is too short to prove anything.")
            continue
        passages.append(passage)
        located.append(Located(quote.passage_id, passage.start + span[0], passage.start + span[1],
                               passage.text[span[0] : span[1]]))  # fmt: skip
    if not located and not facts and not problems:
        problems.append("The claim has no evidence.")
    if not problems:
        quotes = " ".join(item.text for item in located)
        problems += _check_numbers(claim.text, located, facts, evidence)
        problems += _check_periods(claim.text, quotes, passages, facts)
        problems += _check_lengths(claim.text, passages, facts, evidence)
        problems += _check_company(claim.text, quotes, passages, facts)
        problems += _check_scope(passages, facts, evidence)
        if not any(q.passage_id in evidence.one_sided for q in claim.quotes):
            problems += _check_both_sides(claim.text, quotes, passages, facts, evidence)
    return Checked(tuple(problems), tuple(located))


def _check_numbers(
    text: str, located: Sequence[Located], facts: Sequence[Fact], evidence: Evidence
) -> list[str]:
    allowed: set[tuple[Decimal, str]] = set()
    for item in located:
        scale = table_scale(evidence.passages[item.passage_id])
        for figure in figures(item.text):
            allowed.add((figure.value.normalize(), figure.unit))
            if not figure.unit and scale:
                allowed.add((figure.value.normalize(), scale))
    return [
        f"{f.value}{'' if f.unit == '%' else ' '}{f.unit} isn't in the quote.".replace("  ", " ")
        for f in figures(text)
        if (f.value.normalize(), f.unit) not in allowed
        and not (evidence.typed_figures and any(_states(f, fact) for fact in facts))
    ]


def _states(figure: Figure, fact: Fact) -> bool:
    """The typed figure is this fact, rounded no further than the digits it shows."""
    step = Decimal(1).scaleb(-figure.places) * SCALES.get(figure.unit, 1)
    return figure.unit != "%" and abs(abs(fact.value) - figure.full) <= step / 2


def _check_periods(
    text: str, quotes: str, passages: Sequence[Passage], facts: Sequence[Fact]
) -> list[str]:
    """A date or fiscal year in the claim is the filing's own, a figure's, or in the text."""
    source = " ".join([quotes, *(" ".join([*p.table_headings, p.text]) for p in passages)])
    dates = {p.period_end for p in passages} | {f.period_end for f in facts}
    dates |= {d for m in re.finditer(DATE, source, re.I) if (d := _parse_date(m[0]))}
    years = {p.fiscal_year for p in passages} | {f.period_end.year for f in facts}
    years |= {f.fiscal_year for f in facts}
    years |= {int(y) for y in re.findall(r"\b(20\d\d)\b", source)}
    problems = []
    for match in re.finditer(DATE, text, re.I):
        stated = _parse_date(match[0])
        if stated and stated not in dates:
            problems.append(f"{match[0]} doesn't match the evidence.")
    for match in FISCAL_YEAR.finditer(text):
        if _year(match[1]) not in years:
            problems.append(f"Fiscal {_year(match[1])} doesn't match the evidence.")
    periods = {p.fiscal_period for p in passages} | {f.fiscal_period for f in facts}
    for match in QUARTER.finditer(text):
        number = {"first": 1, "second": 2, "third": 3, "fourth": 4}.get((match[1] or "").lower())
        number = number or int(match[2] or match[3])
        named = f"Q{number}" in periods and _year(match[4]) in years
        if not named and match[0].lower() not in source.lower():
            problems.append(f"The evidence isn't for the {match[0]}.")
    return problems


def _length_named(text: str) -> Length | None:
    named = [n for p, n in LENGTHS if re.search(rf"\b(?:{p})\b", text, re.I)]
    return named[0] if named else None


def _check_lengths(
    text: str, passages: Sequence[Passage], facts: Sequence[Fact], evidence: Evidence
) -> list[str]:
    """Catch a nine-month total given as the quarter's, and the reverse."""
    wanted = _length_named(text) or evidence.length
    if wanted is None:
        return []
    problems = []
    for fact in facts:
        if fact.length not in (wanted, "instant"):
            problems.append(
                f"{fact.label} covers {fact.length}, but the claim is about the {wanted}."
            )
    ends = {p.accession: p.period_end for p in passages}
    for figure in figures(text):
        if not figure.money and figure.unit not in SCALES:
            continue
        lengths = {
            f.length
            for f in evidence.filing_facts
            if f.accession in ends
            and abs((f.period_end - ends[f.accession]).days) <= 7
            and f.unit.startswith("USD")
            and _states(figure, f)
        }
        if lengths and wanted not in lengths and "instant" not in lengths:
            covers = sorted(lengths)[0]
            problems.append(
                f"{figure.value} {figure.unit} covers {covers}, but the claim is about the"
                f" {wanted}."
            )
    return problems


def _check_company(
    text: str, quotes: str, passages: Sequence[Passage], facts: Sequence[Fact]
) -> list[str]:
    sources = {p.ticker for p in passages}
    sources |= {c.ticker for c in COMPANIES for f in facts if f.cik == c.cik}
    named = [
        c for c in COMPANIES
        if any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", text) for a in (*c.aliases, c.ticker))
    ]  # fmt: skip
    if not named or any(c.ticker in sources for c in named):
        strangers = [
            c for c in named
            if c.ticker not in sources and not any(a in quotes for a in (*c.aliases, c.ticker))
        ]  # fmt: skip
        return [f"The evidence doesn't mention {c.name}." for c in strangers]
    return [f"The evidence is from another company, not {named[0].name}."]


def _check_scope(
    passages: Sequence[Passage], facts: Sequence[Fact], evidence: Evidence
) -> list[str]:
    if not evidence.accessions:
        return []
    outside = [p for p in passages if p.accession not in evidence.accessions]
    return [f"The {p.form} for {p.period_end} isn't the filing asked about." for p in outside]


def _check_both_sides(
    text: str, quotes: str, passages: Sequence[Passage], facts: Sequence[Fact], evidence: Evidence
) -> list[str]:
    if not evidence.compares_filings or not (CHANGE.search(text) or SAYS_CHANGE.search(text)):
        return []
    sides: set[tuple[str, date]] = {(p.ticker, p.period_end) for p in passages}
    sides |= {(str(f.cik), f.period_end) for f in facts}
    if len({end for _, end in sides}) >= 2 or SAYS_CHANGE.search(quotes):
        return []
    return ["A comparison needs evidence from both filings."]
