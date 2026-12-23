"""Figures for one part of a company, such as AWS, read from the filing itself.

SEC's company facts leave these out, but filings tag them in their own HTML (inline XBRL). A
part is a segment, a product, or a product inside a segment. Nothing here adds parts up.
"""

import html as entities
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation

from filings.companies import BY_CIK, Company
from filings.db import Conn
from filings.facts import CONCEPT_WORDS, CONCEPTS, Fact, name_concept

PARTS_VERSION = "parts.v1"

SEGMENT, PRODUCT = "StatementBusinessSegmentsAxis", "ProductOrServiceAxis"
CONSOLIDATION, OPERATING = "ConsolidationItemsAxis", "OperatingSegmentsMember"
XBRL_NAMESPACES = {
    "ix": r"http://www\.xbrl\.org/2013/inlineXBRL",
    "xbrli": r"http://www\.xbrl\.org/2003/instance",
    "xbrldi": r"http://xbrl\.org/2006/xbrldi",
    "us-gaap": r"http://fasb\.org/us-gaap/\d{4}[\d-]*",
    "srt": r"http://fasb\.org/srt/\d{4}[\d-]*",
}
ATTRIBUTE = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
ZERO = re.compile(r"(?:fixed-zero|zerodash|numdash)$", re.I)
PLAIN_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?|\.\d+")
UNITS = {"iso4217:USD": "USD"}
KNOWN = frozenset(c for _, name in CONCEPT_WORDS for c in CONCEPTS[name])

# What people call a part when the filing's own table calls it something longer.
EVERYDAY = {
    "GoogleSearchOtherMember": ("Google Search",),
    "YouTubeAdvertisingRevenueMember": ("YouTube",),
    "ClientComputingGroupMember": ("CCG",),  # its columns are headed CCG and DCAI
    "DatacenterAndAIMember": ("DCAI",),
}
# "Other revenue" and "reportable segment" don't say which part is meant.
VAGUE = frozenset({("other",), ("all", "other"), ("other", "operating"), ("reportable",),
                   ("unallocated", "expense")})  # fmt: skip
# Words around a part's name that don't change what it is.
AROUND = frozenset({"segment", "revenue", "sale", "net", "total", "business", "division", "unit"})
SAME_WORD = {
    "datacenter": ("data", "center"), "datacentre": ("data", "center"), "centre": ("center",),
    "advertising": ("ad",), "advertisement": ("ad",), "and": (), "&": (),
}  # fmt: skip
KIND_OF_PART = re.compile(r"\b(?:segments?|business|division|unit|product line)\b", re.I)
SALES = re.compile(r"\bsales?\b(?!\s+(?:and|force|team|tax))", re.I)
LOSS = re.compile(r"\b(?:operating\s+)?(?:loss(?:es)?|lose|loses|lost|losing)\b", re.I)


@dataclass(frozen=True)
class Tagged:
    """One tagged figure for a part, before the part has a readable name."""

    concept: str
    segment: str
    product: str
    unit: str
    period_start: date | None
    period_end: date
    value: Decimal

    @property
    def part(self) -> tuple[str, str]:
        return self.segment, self.product


@dataclass(frozen=True)
class _Context:
    segment: str
    product: str
    start: date | None
    end: date


def read_tagged(html: str) -> list[Tagged]:
    """Every known figure that the filing tags for one segment or product. A figure given
    twice with different values is left out, because the filing doesn't say which one holds."""
    names = _prefixes(html)
    contexts = _contexts(html, names)
    units = _units(html, names)
    found: dict[tuple[object, ...], Decimal | None] = {}
    for attributes, text in _numbers(html, names["ix"]):
        prefix, _, concept = attributes.get("name", "").rpartition(":")
        context = contexts.get(attributes.get("contextRef", ""))
        unit = units.get(attributes.get("unitRef", ""))
        if prefix != names["us-gaap"] or concept not in KNOWN or not context or not unit:
            continue
        value = _value(text, attributes)
        if value is None:
            continue
        key = (concept, context, unit)
        found[key] = value if found.get(key, value) == value else None
    return [
        Tagged(concept, c.segment, c.product, unit, c.start, c.end, value)  # type: ignore[attr-defined, arg-type]
        for (concept, c, unit), value in found.items()
        if value is not None
    ]


def _prefixes(html: str) -> dict[str, str]:
    """A tag's prefix is only a nickname. What counts is the address it stands for."""
    declared = {m[2]: m[1] for m in re.finditer(r'xmlns:([\w.-]+)\s*=\s*["\']([^"\']+)', html)}
    names = {}
    for usual, address in XBRL_NAMESPACES.items():
        held = (p for a, p in declared.items() if re.fullmatch(address, a))
        names[usual] = next(held, usual)
    return names


def _contexts(html: str, names: dict[str, str]) -> dict[str, _Context]:
    """Contexts for exactly one segment, one product, or a product in a segment. One that also
    names a region, a customer or a correction covers less than the part, so it's left out."""
    x, d = names["xbrli"], names["xbrldi"]
    found = {}
    for match in re.finditer(rf"<{x}:context\b([^>]*)>(.*?)</{x}:context>", html, re.S | re.I):
        identifier = dict(_attributes(match[1])).get("id", "")
        body = match[2]
        if re.search(rf"<{d}:typedMember\b", body, re.I):
            continue
        members = {
            dict(_attributes(m[1])).get("dimension", "").rpartition(":")[2]: m[2].strip()
            for m in re.finditer(
                rf"<{d}:explicitMember\b([^>]*)>([^<]*)</{d}:explicitMember>", body, re.I
            )
        }
        if members.pop(CONSOLIDATION, OPERATING).rpartition(":")[2] != OPERATING:
            continue
        segment, product = members.pop(SEGMENT, ""), members.pop(PRODUCT, "")
        if members or not (segment or product):
            continue
        dates = {
            m[1].lower(): date.fromisoformat(m[2][:10])
            for m in re.finditer(
                rf"<{x}:(startDate|endDate|instant)>\s*(\d{{4}}-\d\d-\d\d)", body, re.I
            )
        }
        end = dates.get("enddate") or dates.get("instant")
        if end:
            found[identifier] = _Context(
                segment.rpartition(":")[2], product.rpartition(":")[2], dates.get("startdate"), end
            )
    return found


def _units(html: str, names: dict[str, str]) -> dict[str, str]:
    x = names["xbrli"]
    found = {}
    for match in re.finditer(rf"<{x}:unit\b([^>]*)>(.*?)</{x}:unit>", html, re.S | re.I):
        measures = re.findall(rf"<{x}:measure>\s*([^<\s]+)", match[2], re.I)
        if len(measures) == 1 and measures[0] in UNITS:
            found[dict(_attributes(match[1])).get("id", "")] = UNITS[measures[0]]
    return found


def _attributes(text: str) -> Iterator[tuple[str, str]]:
    for match in ATTRIBUTE.finditer(text):
        yield match[1], entities.unescape(match[2] if match[2] is not None else match[3])


def _numbers(html: str, ix: str) -> Iterator[tuple[dict[str, str], str]]:
    """Each tagged number with its text. One number can carry two tags, one inside the other."""
    open_tags: list[tuple[dict[str, str], int]] = []
    for match in re.finditer(rf"<(/?){ix}:nonFraction\b([^>]*?)(/?)>", html, re.I):
        if match[1]:
            if open_tags:
                attributes, start = open_tags.pop()
                inner = re.sub(r"<[^>]+>", "", html[start : match.start()])
                yield attributes, entities.unescape(inner).strip()
        elif not match[3]:
            open_tags.append((dict(_attributes(match[2])), match.end()))


def _value(text: str, attributes: dict[str, str]) -> Decimal | None:
    """The reported amount. `scale` says how the page shortens it, `sign` that it is negative.
    `decimals` only says how exact it is, so it is never used to change the value."""
    if attributes.get("xsi:nil") == "true":
        return None
    if ZERO.search(attributes.get("format", "")):
        return Decimal(0)
    if not PLAIN_NUMBER.fullmatch(text):
        return None
    try:
        value = Decimal(text.replace(",", "")).scaleb(int(attributes.get("scale") or 0))
    except (InvalidOperation, ValueError):
        return None
    return -value if attributes.get("sign") == "-" else value


# --- names --------------------------------------------------------------------------------


def read_names(labels: str) -> dict[str, tuple[str, ...]]:
    """What the filing calls each part, from its label file. The name it prints in its tables
    comes first."""
    places = {}
    texts: dict[str, list[tuple[str, str]]] = {}
    links = []
    for match in re.finditer(r"<(?:[\w.-]+:)?(loc|labelArc)\b([^>]*)>", labels):
        held = dict(_attributes(match[2]))
        if match[1] == "loc":
            place = held.get("xlink:href", "").rpartition("#")[2]
            places[held.get("xlink:label", "")] = place.rpartition("_")[2]
        else:
            links.append((held.get("xlink:from", ""), held.get("xlink:to", "")))
    for match in re.finditer(r"<(?:[\w.-]+:)?label\b([^>]*)>([^<]*)</(?:[\w.-]+:)?label>", labels):
        held = dict(_attributes(match[1]))
        role = held.get("xlink:role", "").rpartition("/")[2]
        texts.setdefault(held.get("xlink:label", ""), []).append((role, match[2]))
    order = {"terseLabel": 0, "verboseLabel": 1, "label": 2}
    names: dict[str, tuple[str, ...]] = {}
    for place, label in links:
        member = places.get(place, "")
        if not member.endswith("Member"):
            continue
        given = [(r, _tidy(t)) for r, t in texts.get(label, []) if r != "documentation"]
        # "Systems revenue" is a table row, not a name. The plain label is better then.
        given.sort(key=lambda g: (_is_row(g[1]), order.get(g[0], 3)))
        found = [*names.get(member, ()), *(t for _, t in given if t)]
        names[member] = tuple(dict.fromkeys(found))
    return names


def _tidy(text: str) -> str:
    plain = " ".join(entities.unescape(entities.unescape(text)).split())
    return re.sub(r"\s*\[Member\]$|:$", "", plain).strip()


def _is_row(name: str) -> bool:
    return bool(re.search(r"\b(?:sales|revenues?)\b", name, re.I))


def names_for(member: str, given: Mapping[str, tuple[str, ...]]) -> tuple[str, ...]:
    """Every name for a part. Without a label file, its tag is split into words."""
    spelled = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", member.removesuffix("Member"))
    return tuple(dict.fromkeys([*(given.get(member) or (spelled,)), *EVERYDAY.get(member, ())]))


# --- storage ------------------------------------------------------------------------------


@dataclass(frozen=True)
class PartFact:
    """A figure with every name its part goes by."""

    fact: Fact
    names: tuple[str, ...]
    segment: str
    product: str

    @property
    def key(self) -> tuple[str, str]:
        return self.segment, self.product


def store_parts(
    conn: Conn, accession: str, tagged: Sequence[Tagged], given: Mapping[str, tuple[str, ...]]
) -> int:
    """Replace one filing's part figures in a single transaction."""
    with conn.transaction(), conn.cursor() as cursor:
        cursor.execute("DELETE FROM part_facts WHERE accession = %s", (accession,))
        cursor.executemany(
            "INSERT INTO part_facts (accession, concept, segment, product, names, unit,"
            " period_start, period_end, value) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [
                (accession, t.concept, t.segment, t.product,
                 list(names_for(t.product or t.segment, given)), t.unit, t.period_start,
                 t.period_end, t.value)
                for t in tagged
            ],
        )  # fmt: skip
        cursor.execute(
            "UPDATE filings SET parts_version = %s WHERE accession = %s",
            (PARTS_VERSION, accession),
        )
    return len(tagged)


def load_parts(conn: Conn, accessions: Sequence[str]) -> list[PartFact]:
    rows = conn.execute(
        "SELECT f.cik, p.concept, p.unit, p.period_start, p.period_end, p.value, p.accession,"
        " f.form, f.fiscal_year, f.fiscal_period, f.filed_at, p.names, p.segment, p.product"
        " FROM part_facts p JOIN filings f USING (accession) WHERE p.accession = ANY(%s)"
        " ORDER BY p.id", (list(accessions),),
    ).fetchall()  # fmt: skip
    return [
        PartFact(
            Fact(cik=r[0], concept=r[1], label=f"{r[11][0]} {r[1]}", unit=r[2], period_start=r[3],
                 period_end=r[4], value=r[5], accession=r[6], form=r[7], fiscal_year=r[8],
                 fiscal_period=r[9], filed=r[10], part=r[11][0]),
            tuple(r[11]), r[12], r[13],
        )
        for r in rows
    ]  # fmt: skip


# --- which part a question names ----------------------------------------------------------

Key = tuple[str, str]  # segment and product, as tagged
NAME = "\x00"  # stands where a part's name was


@dataclass(frozen=True)
class Asked:
    """The parts a text names, and the text with each name replaced by NAME."""

    parts: tuple[dict[Key, str], ...]  # for each name in the text: the parts it fits
    concept: str | None
    marked: str

    @property
    def rest(self) -> str:
        return self.marked.replace(NAME, " ")

    @property
    def whole_too(self) -> bool:
        """It asks for the whole company as well, as in "Amazon's total and AWS revenue"."""
        name = self.concept or ""
        pattern = next((p for p, n in CONCEPT_WORDS if n == name), "")
        said = len(re.findall(rf"\b(?:{pattern})(?!\w)", self.rest, re.I)) if pattern else 0
        return said > len(self.parts) or bool(re.search(r"\b(?:total|overall)\b", self.rest, re.I))

    def among(self, held: Sequence[PartFact]) -> list[list[list[Fact]]]:
        """For each name in the text, the figures it could mean. Usually that is one list. A
        segment and a product can share a name but not a figure, and then it is both."""
        out = []
        for fits in self.parts:
            groups: dict[Key, list[Fact]] = {}
            for part in held:
                if part.key in fits:
                    named = replace(part.fact, part=fits[part.key])
                    groups.setdefault(part.key, []).append(named)
            # A product counted inside one segment stands for the product only when nothing
            # gives the product as a whole and no second segment has a share of it.
            whole = {key: group for key, group in groups.items() if "" in key}
            out.append(_joined(whole or (groups if len(groups) == 1 else {})))
        return out


def _joined(groups: Mapping[Key, list[Fact]]) -> list[list[Fact]]:
    """One list when everything under this name agrees. Otherwise one each, told apart."""
    merged: dict[tuple[object, ...], Fact] = {}
    agree = True
    for fact in (f for group in groups.values() for f in group):
        place = (fact.accession, fact.concept, fact.unit, fact.period_start, fact.period_end)
        agree = merged.setdefault(place, fact).value == fact.value and agree
    if agree:
        return [list(merged.values())] if merged else []
    kinds = ["segment" if key[0] else "product line" for key in groups]
    if len(set(kinds)) < len(kinds):
        return []  # nothing left to tell them apart
    return [
        [replace(f, part=f"{f.part} ({kind})") for f in group]
        for kind, group in sorted(zip(kinds, groups.values(), strict=True), key=lambda g: g[0],
                                  reverse=True)
    ]  # fmt: skip


def _words(text: str) -> list[tuple[str, int, int]]:
    """Words as compared: lower case, singular, "and" left out, each with its place."""
    found = []
    for match in re.finditer(r"&|[a-z0-9]+", text, re.I):
        word = match[0].lower()
        if word == "s" and text[max(match.start() - 1, 0)] in "'\u2019":
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        word = "ad" if word == "ads" else word
        found += [(w, match.start(), match.end()) for w in SAME_WORD.get(word, (word,))]
    return found


def _forms(name: str, company: Company) -> set[tuple[str, ...]]:
    """The word sequences that mean this name: "Intel Foundry", or "Foundry" after "Intel",
    and "Advertising services" or just "advertising"."""
    owners = {tuple(w for w, *_ in _words(a)) for a in company.aliases}
    words = [w for w, *_ in _words(name)]
    while words and words[-1] in AROUND:
        words.pop()
    while words and words[0] in AROUND:
        words.pop(0)
    found = {tuple(words)}
    if words[-1:] in (["service"], ["product"]):
        found.add(tuple(words[:-1]))
    for owner in owners:
        if tuple(words[: len(owner)]) == owner:
            found.add(tuple(words[len(owner) :]))
    return {form for form in found if form and form not in VAGUE | owners}


def mistaken_whole(text: str, held: Sequence[PartFact], facts: Sequence[Fact]) -> str | None:
    """The part a sentence gives the whole company's figure to, as in "AWS revenue was" all of
    Amazon's. "AWS made up most of Amazon's revenue" is fine."""
    named = find_part(text, held)
    if named is None or any(f.part for f in facts):
        return None
    for name in {n for f in facts for n, tags in CONCEPTS.items() if f.concept in tags}:
        words = "|".join(p for p, n in CONCEPT_WORDS if n == name)
        if name == "revenue":
            words += "|sales"
        if name == "operating income":
            words += "|operating loss"
        owner = rf"{NAME}(?:['\u2019]s)?\s+(?:\w+\s+)?(?:{words})\b"
        source = rf"\b(?:{words})\s+(?:from|for|of|in|at)\s+(?:the\s+)?{NAME}"
        if re.search(f"{owner}|{source}", named.marked, re.I):
            return next(iter(named.parts[0].values()))
    return None


def find_part(question: str, held: Sequence[PartFact]) -> Asked | None:
    """The parts a question names, longest name first: "Client and Gaming" is one segment,
    not two products."""
    fits: dict[tuple[str, ...], dict[Key, str]] = {}
    for key, names, cik in sorted({(p.key, p.names, p.fact.cik) for p in held}):
        everyday = EVERYDAY.get(key[1] or key[0], ())
        for name in names:
            # An everyday name finds the part. The answer uses the filing's own name.
            shown = names[0] if name in everyday else name.removesuffix(" Segment")
            for form in _forms(name, BY_CIK[cik]):
                fits.setdefault(form, {}).setdefault(key, shown)
    words = _words(question)
    taken = [False] * len(words)
    found: list[tuple[int, int, dict[Key, str]]] = []
    for form in sorted(fits, key=lambda f: (-len(f), f)):
        for at in range(len(words) - len(form) + 1):
            here = range(at, at + len(form))
            if tuple(words[i][0] for i in here) == form and not any(taken[i] for i in here):
                found.append((words[at][1], words[at + len(form) - 1][2], fits[form]))
                for i in here:
                    taken[i] = True
                break
    if not found:
        return None
    marked = question
    for start, end, _ in sorted(found, key=lambda f: -f[0]):
        marked = f"{marked[:start]}{NAME}{marked[end:]}"
    marked = KIND_OF_PART.sub(" ", marked)
    concept = name_concept(marked)
    if concept is None and SALES.search(marked):
        concept, marked = "revenue", SALES.sub("revenue", marked)
    elif concept is None and LOSS.search(marked):
        concept, marked = "operating income", LOSS.sub("operating income", marked)
    return Asked(tuple(f[2] for f in sorted(found, key=lambda f: f[0])), concept, marked)
