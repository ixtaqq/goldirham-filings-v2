"""Numbers stated in text, and the difference between two of them.

The model may point at two numbers it quoted, one from an earlier filing and one from a later
one. Code decides whether they count the same thing and works out the change. When it can't
tell, it refuses, and the answer gives both numbers without a difference.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from filings.companies import COMPANIES
from filings.resolve import DATE, FISCAL_YEAR, LENGTHS, _parse_date, _year
from filings.search import Passage

SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9, "trillion": 10**12}
# SEC tables often put the sign in its own cell: "117 | %".
PERCENT_CELL = re.compile(r"(\d)(\)?)\s*\|\s*%")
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


@dataclass(frozen=True)
class Figure:
    value: Decimal
    unit: str  # "", "%", "thousand", "million", ...
    currency: str  # "$", or "" when it isn't written as money
    places: int
    start: int = 0
    end: int = 0

    @property
    def full(self) -> Decimal:
        return self.value * SCALES.get(self.unit, 1)

    @property
    def kind(self) -> str:
        return "%" if self.unit == "%" else self.currency or "count"


def figures(text: str) -> list[Figure]:
    """Numbers that state an amount. Dates, years, form names and Item numbers aren't."""
    text = PERCENT_CELL.sub(r"\1%\2", text)
    text = NOT_FIGURES.sub(lambda m: " " * len(m[0]), text)
    found = []
    for match in NUMBER.finditer(text):
        unit = (match[3] or "").lower()
        if unit.startswith("percent"):
            unit = "%"
        digits = match[2].replace(",", "")
        places = len(digits.partition(".")[2])
        found.append(
            Figure(Decimal(digits), unit, match[1] or "", places, match.start(), match.end())
        )
    return found


# --- the difference between two of them ---------------------------------------------------

SENTENCE = re.compile(r"[^\n]+?(?:[.!?](?=\s+[A-Z•\"“])|(?=\n)|$)")
UP = re.compile(
    r"\b(?:increas\w*|grew|grow\w*|r[oi]se[ns]?|rising|higher|more|added|gain\w*|expand\w*|up)\b",
    re.I,
)
DOWN = re.compile(
    r"\b(?:decreas\w*|declin\w*|fell|fall\w*|lower\w*|fewer|less|reduc\w*|shr[aiu]nk\w*|down"
    r"|drop\w*)\b",
    re.I,
)
# "An increase of 6%" is a change already, and "from $4 billion" is the figure before it.
ALREADY = re.compile(
    rf"(?:{UP.pattern}|{DOWN.pattern}|\bchang\w*)(?:\s+(?!to\b)[^\s,;]+){{0,8}}\s*$"
    r"|\b(?:from|versus|vs\.?|compared\s+(?:to|with)|against)(?:\s+[\w'’-]+){0,2}\s*$"
    r"|\bor\s*$",
    re.I,
)
# "Note 7", "ASC 280" and the end of "13-16%" aren't amounts.
NAMES_SOMETHING = re.compile(
    r"\b(?:notes?|asc|asu|topics?|sections?|exhibits?|rules?|tables?|pages?|levels?|no\.|class"
    r"|phases?|part|items?|chapters?|tiers?|figures?)\s*$|[\d%][-–—]\s*$|\(\s*$",
    re.I,
)
CHANGE_AFTER = re.compile(r"\s*(?:net\s+)?(?:change|increase|decrease|decline|reduction)\b", re.I)
TIME = re.compile(r"[-\s]*(?:days?|weeks?|months?|years?|hours?)\b", re.I)
# What might happen isn't what did. "May 31" is only a month.
MAYBE = re.compile(
    r"\b(?:expect\w*|anticipat\w*|estimate[sd]?|(?-i:may|MAY)|might|could|would|will|hypothetical\w*"
    r"|assum\w*|plan(?:s|ned)?|intend\w*|target\w*|if|subsequent\s+to)\b",
    re.I,
)
ABOUT = re.compile(r"\b(?:approximately|about|around|roughly|nearly|almost)\s*$", re.I)
LIMIT = re.compile(
    r"\b(?:over|more\s+than|less\s+than|fewer\s+than|at\s+least|at\s+most|up\s+to|exceed\w*"
    r"|in\s+excess\s+of|under|below|above|between)\s*$",
    re.I,
)
BALANCE = re.compile(rf"\b(?:as\s+of|at)\s+(?:the\s+end\b|{DATE})", re.I)
# Broadcom writes six months as "the two fiscal quarters ended".
SEVERAL_QUARTERS = (
    (r"two\s+(?:fiscal\s+)?quarters", "half"),
    (r"three\s+(?:fiscal\s+)?quarters", "nine months"),
    (r"four\s+(?:fiscal\s+)?quarters", "year"),
)
# A company has this many on a day. Any other count, such as systems sold, adds up over time.
ON_A_DAY = re.compile(
    r"(?:\s+(?!(?:to|for|by|in|of|from|at|with|per|and|or)\b)[a-z'’-]+){0,3}?\s+(?:employees|people"
    r"|workers|engineers|staff|customers|suppliers|countries|locations|offices|facilities|stores"
    r"|patents|stockholders|shareholders|subscribers|users)\b",
    re.I,
)
# Those who came or went are counted over time as well.
CAME_OR_WENT = re.compile(
    r"\b(?:hir(?:ed|ing|es?)|recruit\w*|join(?:ed|ing)|left|laid\s+off|layoffs?|terminat\w*"
    r"|resign\w*|sold|clos(?:ed|ing|ures?)|open(?:ed|ing)|acquir\w*|issued|granted|filed)\b",
    re.I,
)
# Two sentences that differ in one of these are about different amounts, however alike.
TELLING = re.compile(
    r"\b(?:positive|negative|favorable|unfavorable|gains?|loss(?:es)?|gross|net|basic|diluted"
    r"|current|non-?current|class\s+[a-z]|assets?|liabilit(?:y|ies)|realized|unrealized|domestic"
    r"|foreign|before|after|excluding|short-term|long-term|gaap|non-gaap)(?:ly)?\b",
    re.I,
)
WORD = re.compile(r"[A-Za-z][A-Za-z'’&-]+")
# Words that say nothing about what is counted.
NEUTRAL = re.compile(
    r"(?:a|an|the|of|in|on|at|to|for|by|as|and|or|is|are|was|were|be|been|has|have|had|its|our|we"
    r"|us|it|that|this|these|which|who|from|with|than|not|no|about|approximately|around|nearly"
    r"|january|february|march|april|may|june|july|august|september|october|november|december"
    r"|quarters?|months?|years?|fiscal|ended|ending|first|second|third|fourth|period|compared"
    r"|million|billion|thousand|trillion|percent|total|filings?|reports?|reported|said|stated"
    r"|annual|quarterly|latest|recent|most|earlier|later|respectively|including|also)",
    re.I,
)


@dataclass(frozen=True)
class Worked:
    """A change code worked out from two quoted numbers."""

    difference: str
    percent: str
    up: bool
    rounded: bool
    how: str  # "6,200 less 6,000"

    def shown(self, signed: bool) -> str:
        """Signed unless the sentence already says which way it went."""
        sign = "about " if self.rounded else ""
        sign += ("+" if self.up else "-") if signed else ""
        percent = f" ({sign}{self.percent})" if self.percent else ""
        return f"{sign}{self.difference}{percent}"


@dataclass(frozen=True)
class _Stated:
    figure: Figure
    sentence: str
    passage: Passage

    @property
    def before(self) -> str:
        return self.sentence[: self.figure.start]


def _sentences(passage: Passage, start: int, end: int) -> list[str]:
    """The whole sentences a quote touches. Offsets are into the filing section."""
    low, high = start - passage.start, end - passage.start
    return [
        m[0] for m in SENTENCE.finditer(passage.text) if m.start() < high and m.end() > low
    ]  # fmt: skip


def _find(typed: str, quotes: Sequence[tuple[str, int, int, Passage]]) -> list[_Stated]:
    """Everywhere the quotes state this number."""
    wanted = figures(typed)
    if len(wanted) != 1:
        return []
    found: dict[tuple[str, str, int], _Stated] = {}
    for text, start, end, passage in quotes:
        quoted = {(f.value, f.unit, f.currency) for f in figures(text)}
        for sentence in _sentences(passage, start, end):
            for f in figures(sentence):
                same = f.value == wanted[0].value and wanted[0].unit in ("", f.unit)
                if same and (f.value, f.unit, f.currency) in quoted:
                    found[passage.accession, sentence, f.start] = _Stated(f, sentence, passage)
    return list(found.values())


def _stems(text: str) -> set[str]:
    """Words that say what is counted, cut short so "supporting" matches "support"."""
    return {w[:6].lower() for w in WORD.findall(text) if not NEUTRAL.fullmatch(w)}


def _counted(stated: _Stated) -> str:
    """The noun after a plain count: "6,000 employees". An age, "Jane Doe, 59, joined", has none."""
    after = re.match(r"[ \w'’-]*", stated.sentence[stated.figure.end :])
    nouns = [w for w in WORD.findall(after[0] if after else "") if not NEUTRAL.fullmatch(w)]
    return nouns[0][:6].lower() if nouns else ""


def _on_a_day(stated: _Stated) -> bool:
    after = stated.sentence[stated.figure.end :]
    return bool(ON_A_DAY.match(after)) and not CAME_OR_WENT.search(stated.sentence)


def _length(stated: _Stated) -> str:
    """How long a time the number covers, or "" when the sentence doesn't say."""
    lengths = (*LENGTHS, *SEVERAL_QUARTERS)
    named = {n for p, n in lengths if re.search(rf"\b(?:{p})\b", stated.sentence, re.I)}
    if BALANCE.search(stated.sentence):
        return "" if named else "balance"
    if len(named) > 1:
        return ""
    if named:
        return named.pop()
    return "year" if stated.passage.form == "10-K" else ""


def _is_older(stated: _Stated) -> bool:
    """The sentence only speaks of a time before the filing's own period."""
    end, year = stated.passage.period_end, stated.passage.fiscal_year
    text = stated.sentence
    dates = [d for m in re.finditer(DATE, text, re.I) if (d := _parse_date(m[0]))]
    if dates and max(dates) < date.fromordinal(end.toordinal() - 7):
        return True
    fiscal = [_year(m[1]) for m in FISCAL_YEAR.finditer(text)]
    if fiscal:
        return max(fiscal) < (year or end.year)
    plain = [int(y) for y in re.findall(r"\b(20\d\d)\b", text)]
    return not dates and bool(plain) and max(plain) < end.year


def _problem(stated: _Stated) -> str:
    """Why one number can't be used, or ""."""
    shown = stated.sentence[stated.figure.start : stated.figure.end].strip()
    if "|" in stated.sentence:
        return f"{shown} is in a table. Only numbers stated in a sentence can be compared."
    alike = [f for f in figures(stated.sentence) if f.kind == stated.figure.kind]
    if len(alike) > 1:
        return f"The sentence with {shown} gives more than one number like it."
    if NAMES_SOMETHING.search(stated.before) or TIME.match(stated.sentence, stated.figure.end):
        return f"{shown} isn't an amount."
    if MAYBE.search(stated.sentence):
        return f"The sentence with {shown} is about what may happen."
    if ALREADY.search(stated.before) or CHANGE_AFTER.match(stated.sentence, stated.figure.end):
        return f"{shown} is a change or an older figure, not an amount for that filing's period."
    if LIMIT.search(stated.before):
        return f"{shown} is only a limit."
    if _is_older(stated):
        return f"{shown} is from before that filing's period."
    return ""


def _pair_problem(old: _Stated, new: _Stated, claim: str) -> str:
    """Why two numbers can't be compared with each other, or ""."""
    if old.figure.kind != new.figure.kind or bool(old.figure.unit) != bool(new.figure.unit):
        return "The two numbers aren't in the same unit."
    lengths = {_length(old), _length(new)}
    if old.figure.kind == "count" and not old.figure.unit:
        if not _counted(old) or _counted(old) != _counted(new):
            return "The two numbers don't count the same thing."
        if _on_a_day(old) and _on_a_day(new) and lengths <= {"", "balance", "year"}:
            lengths = {"balance"}  # staff at a year's end can be set against staff at a quarter's
    if lengths in ({""}, {"year", ""}):
        return "The filings don't say what length of time both numbers cover."
    if len(lengths) > 1:
        return "The two numbers don't cover the same length of time."
    first, second = _stems(old.sentence), _stems(new.sentence)
    # Filings repeat their wording. An amount in a sentence that says something else is
    # probably something else. A count is told apart by its noun too.
    alike = 0.4 if old.figure.kind == "count" else 0.75
    if len(first & second) < alike * len(first | second):
        return "The two sentences aren't about the same thing."
    if {m.lower() for m in TELLING.findall(old.sentence)} != {
        m.lower() for m in TELLING.findall(new.sentence)
    }:
        return "The two sentences aren't about the same thing."
    company = next(c for c in COMPANIES if c.ticker == old.passage.ticker)
    told = _stems(claim) - {s for name in (*company.names, company.ticker) for s in _stems(name)}
    if not told & first or told & first != told & second:
        return "What the claim is about must be in both quoted sentences."
    return ""


def work_out(
    earlier: str, later: str, claim: str, quotes: Sequence[tuple[str, int, int, Passage]]
) -> Worked | str:
    """The change between two quoted numbers, or why it can't be worked out.

    `quotes` holds each quote's words, where they are in the filing section, and its passage."""
    olds, news = _find(earlier, quotes), _find(later, quotes)
    for typed, held in ((earlier, olds), (later, news)):
        if not held:
            return f"{typed} isn't a number in one of the quotes."
    pairs = [
        (o, n) for o in olds for n in news
        if o.passage.ticker == n.passage.ticker and o.passage.period_end < n.passage.period_end
    ]  # fmt: skip
    if not pairs:
        return "A calculation needs one number from an earlier filing and one from a later one."
    if len(pairs) > 1:
        return "A number appears more than once in the quotes. Use shorter quotes."
    old, new = pairs[0]
    if problem := _problem(old) or _problem(new) or _pair_problem(old, new, claim):
        return problem
    return _subtract(old, new, claim)


def _subtract(old: _Stated, new: _Stated, claim: str) -> Worked | str:
    a, b = old.figure, new.figure
    unit = a.unit if SCALES.get(a.unit, 1) <= SCALES.get(b.unit, 1) else b.unit
    scale = SCALES.get(unit, 1)
    change = (b.full - a.full) / scale
    if not change:
        return "The two numbers are the same. Say so without a calculation."
    if max(a.full, b.full) >= 5 * min(a.full, b.full):
        # A share split, or two different things after all.
        return "The two numbers are too far apart to be the same thing."
    says_up, says_down = bool(UP.search(claim)), bool(DOWN.search(claim))
    if says_up and says_down:
        return "Give one change in each claim."
    if (says_up and change < 0) or (says_down and change > 0):
        return "The number went the other way."
    places = max(a.places, b.places) if a.unit == b.unit else 0
    word = {"%": " percentage point" + ("" if abs(change) == 1 else "s")}.get(unit, f" {unit}")
    rounded = bool(unit in SCALES or ABOUT.search(old.before) or ABOUT.search(new.before))
    size = f"{a.currency}{abs(change):,.{places}f}{word}".rstrip()
    percent = ""
    if unit != "%" and a.value > 0:
        # A percentage from rounded numbers is no more exact than they are.
        percent = f"{abs(change) * scale / a.full * 100:.{0 if rounded else 1}f}%"
    shown = [s.sentence[s.figure.start : s.figure.end].strip() for s in (new, old)]
    return Worked(size, percent, change > 0, rounded, f"{shown[0]} less {shown[1]}")
