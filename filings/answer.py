"""Answer one question with checked claims.

    resolve -> gather -> ask the model -> maybe gather once more -> check -> maybe repair

At most three chat calls and one embedding request. Resolving, gathering, checking and
rendering are code. The model only chooses evidence and writes sentences.
"""

import hashlib
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from filings import facts as fin
from filings.ai.gateway import Gateway
from filings.arithmetic import DOWN, UP
from filings.changes import FilingInfo, as_passages, compare_filings, info
from filings.companies import BY_TICKER
from filings.config import Purpose
from filings.db import Conn
from filings.embed import QueryEmbedder
from filings.errors import FilingsError, QuotaSpent, Unavailable
from filings.facts import Fact, FactView, Length
from filings.parts import Asked, PartFact, find_part, load_parts
from filings.resolve import GROWTH, Filing, Scope, is_plain_figure, plain_figure, resolve
from filings.search import Mode, Passage, get_passage, load_filings, search
from filings.verify import (
    REFERENCE,
    Checked,
    Claim,
    Evidence,
    Quote,
    check,
    covers_both_sides,
    says_absent,
    without_absence,
)

PROMPT_VERSION = "answer.v3"
PROMPT = Path(__file__).parent.parent / "prompts" / f"{PROMPT_VERSION}.txt"
MAX_CHAT_CALLS = 3
MAX_QUESTION = 500
PASSAGES = 8
PASSAGES_SMALL = 5  # what fits in Groq's free limit of 8,000 tokens a request
MAX_REQUESTS = 3
MAX_CLAIMS = 5

Status = Literal[
    "answered", "partial", "declined", "needs_company", "changes", "quota", "unavailable"
]  # fmt: skip
Stage = Literal["finding", "reading", "checking"]


# --- what the model returns ---------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftRequest(_Strict):
    tool: Literal["search", "fact", "passage", "compare"]
    query: str = Field(description="Search words, a figure's plain name, or a section's name")
    ticker: str = Field(description="A ticker in scope, or an empty string for all")
    passage_id: str = Field(description="For 'passage' only, such as P3. Otherwise empty")


class DraftQuote(_Strict):
    passage_id: str
    quote: str


class DraftCalculation(_Strict):
    earlier: str = Field(description="The number in the earlier filing's quote, copied exactly")
    later: str = Field(description="The number in the later filing's quote, copied exactly")


class DraftClaim(_Strict):
    text: str
    fact_ids: list[str]
    evidence: list[DraftQuote]
    calculations: list[DraftCalculation] = Field(default_factory=list)


class Draft(_Strict):
    action: Literal["answer", "need_evidence"]
    requests: list[DraftRequest]
    claims: list[DraftClaim]
    not_found: list[str]


def strict_expand(schema: dict[str, Any]) -> dict[str, Any]:
    """Write references out in full and require every field, as free providers expect."""
    definitions = schema.pop("$defs", {})

    def expand(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return expand(definitions[node["$ref"].rsplit("/", 1)[1]])
            full = {k: expand(v) for k, v in node.items() if k != "title" or not isinstance(v, str)}
            if "properties" in full:
                full["required"] = list(full["properties"])
            return full
        return [expand(v) for v in node] if isinstance(node, list) else node

    expanded: dict[str, Any] = expand(schema)
    return expanded


def parse_draft(raw: str) -> Draft:
    text = raw.strip()
    if fenced := re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S):
        text = fenced[1]
    return Draft.model_validate_json(text)


# --- what the visitor gets ----------------------------------------------------------------


class QuoteView(BaseModel):
    """The supporting words, and where they are in the filing."""

    text: str
    label: str
    ticker: str
    accession: str
    section: str
    section_title: str
    start: int
    end: int
    source_url: str


class ClaimView(BaseModel):
    text: str
    quotes: list[QuoteView] = Field(default_factory=list)
    facts: list[FactView] = Field(default_factory=list)
    computed: bool = Field(default=False, description="Contains a change that code calculated")


class ComparisonLink(BaseModel):
    old: str
    new: str
    section: str
    edited: int = 0
    added: int = 0
    removed: int = 0


class AnswerResult(BaseModel):
    status: Status
    question: str
    message: str = ""
    claims: list[ClaimView] = Field(default_factory=list)
    not_found: list[str] = Field(default_factory=list)
    removed: int = Field(default=0, description="Drafted claims dropped for failing a check")
    scope: str = ""
    note: str = Field(default="", description="Which filings were compared, and why")
    closest: list[Passage] = Field(default_factory=list)
    nearest_filings: list[FilingInfo] = Field(default_factory=list)
    nearest_facts: list[FactView] = Field(
        default_factory=list, description="Reported figures for a different length of time"
    )
    comparison: ComparisonLink | None = None
    search_mode: Mode | None = None
    model: str | None = None
    prompt_version: str = PROMPT_VERSION
    chat_calls: int = 0
    latency_ms: int = 0
    resets_at: datetime | None = None
    from_cache: bool = False


@dataclass
class Bundle:
    """The evidence gathered for one question, numbered as the model sees it."""

    passages: dict[str, Passage] = field(default_factory=dict)
    references: dict[str, tuple[Fact, ...]] = field(default_factory=dict)
    one_sided: set[str] = field(default_factory=set)
    notes: dict[str, str] = field(default_factory=dict)
    parts: list[PartFact] = field(default_factory=list)  # of every filing in scope
    mode: Mode | None = None

    def add_passage(self, passage: Passage, note: str = "", one_sided: bool = False) -> str:
        for key, held in self.passages.items():
            if (held.accession, held.section) == (passage.accession, passage.section) and (
                held.start <= passage.start and passage.end <= held.end
            ):
                return key
        key = f"P{len(self.passages) + 1}"
        self.passages[key] = passage
        if note:
            self.notes[key] = note
        if one_sided:
            self.one_sided.add(key)
        return key

    def add_fact(self, fact: Fact) -> str:
        for key, held in self.references.items():
            if held == (fact,):
                return key
        key = f"F{sum(k.startswith('F') for k in self.references) + 1}"
        self.references[key] = (fact,)
        return key

    def add_change(self, old: Fact, new: Fact) -> None:
        if fin.change(old, new) and (old, new) not in self.references.values():
            key = f"C{sum(k.startswith('C') for k in self.references) + 1}"
            self.references[key] = (old, new)


# --- the loop -----------------------------------------------------------------------------


def answer(conn: Conn, gateway: Gateway, question: str, **options: Any) -> AnswerResult:
    """Run the whole loop and return only the result."""
    for event in answer_events(conn, gateway, question, **options):
        if isinstance(event, AnswerResult):
            return event
    raise Unavailable("No answer was produced.")


def answer_events(
    conn: Conn,
    gateway: Gateway,
    question: str,
    *,
    purpose: Purpose = "live",
    models: Sequence[str] | None = None,
    use_cache: bool = True,
    before_model: Callable[[], None] | None = None,
) -> Iterator[Stage | AnswerResult]:
    """Yield each step as it starts, then the result.

    `before_model` runs once, just before anything that spends quota, and may raise
    QuotaSpent. Answers that need no model never reach it."""
    question = " ".join(question.split())[:MAX_QUESTION]
    yield "finding"
    filings = load_filings(conn)
    scope = resolve(question, filings)
    parts = load_parts(conn, scope.accessions)
    asked = find_part(question, parts)
    if asked and asked.concept is None:
        asked = None  # "What does it say about AWS?" asks for words, not a figure
    elif asked and asked.concept != scope.concept:
        scope = resolve(question, filings, asked.concept)
    if asked is None and (everyday := plain_figure(question, filings)):
        scope = everyday
    if scope.status != "ok":
        yield AnswerResult(
            status="needs_company" if scope.status == "needs_company" else "declined",
            question=question, message=scope.message,
            nearest_filings=[info(f) for f in scope.nearest],
        )  # fmt: skip
        return
    if not scope.filings:
        names = ", ".join(BY_TICKER[t].name for t in scope.tickers)
        yield AnswerResult(status="declined", question=question,
                           message=f"No {names} filings are indexed yet.")  # fmt: skip
        return
    if asked:
        plain = is_plain_figure(asked.rest, scope) and not asked.whole_too
    else:
        plain = everyday is not None
    if plain and (direct := _direct_figure(conn, question, scope, asked, parts)):
        yield direct
        return

    ladder = list(models or gateway.config.answer_models)
    key = _cache_key(conn, question, scope, ladder)
    if use_cache and (saved := _load(conn, key)):
        yield saved
        return

    if plain and (others := _other_lengths(conn, scope, asked, parts)):
        yield AnswerResult(
            status="declined", question=question, scope=scope.label, note=scope.note,
            nearest_facts=others,
            message=f"{others[0].company} doesn't report {others[0].name} for the {scope.length}"
            " on its own in that filing. This is what it reports.",
        )  # fmt: skip
        return

    blocked: QuotaSpent | None = None
    try:
        if before_model:
            before_model()
    except QuotaSpent as error:
        blocked = error
    embedder = None if blocked else QueryEmbedder(conn, gateway, purpose)
    bundle, link = _gather(
        conn, question, scope, embedder, gateway.config.embedding_model, asked, parts
    )
    base = AnswerResult(
        status="declined", question=question, scope=scope.label, note=scope.note, comparison=link,
        search_mode=bundle.mode, closest=list(bundle.passages.values())[:3],
        nearest_facts=_other_lengths(conn, scope, asked, parts),
    )  # fmt: skip
    yield "reading"
    writer = _Writer(gateway, purpose, ladder, question, scope, bundle)
    try:
        if blocked:
            raise blocked
        draft = writer.ask()
        if draft.action == "need_evidence" and draft.requests:
            for request in draft.requests[:MAX_REQUESTS]:
                _fetch(conn, request, scope, bundle, link)
            draft = writer.ask(final=True)
        yield "checking"
        evidence = _evidence(conn, scope, bundle)
        kept, failed, absent = _split(draft, evidence)
        half = bool(kept) and not covers_both_sides(kept, evidence)
        if (failed or half) and writer.calls < MAX_CHAT_CALLS:
            try:
                fixed = writer.repair(failed, half)
            except FilingsError:
                pass  # keep what already passed
            else:
                more, failed, unsaid = _split(fixed, evidence)
                kept += [pair for pair in more if pair[0].text not in {c.text for c, _ in kept}]
                absent += unsaid
                half = not covers_both_sides(kept, evidence)
    except FilingsError as error:
        if link:
            yield _changes_only(base, link, error)
            return
        if not isinstance(error, QuotaSpent):
            yield base.model_copy(update={"status": "unavailable", "message": str(error)})
            return
        yield base.model_copy(update={
            "status": "quota", "resets_at": error.resets_at,
            "message": f"{error} These passages are the closest match, and search, figures and"
            " comparisons still work.",
        })  # fmt: skip
        return

    claims = [render(claim, checked, bundle) for claim, checked in kept[:MAX_CLAIMS]]
    missing = [m.strip() for m in draft.not_found if m.strip()] or absent
    if claims and half:
        missing.append("What the other filing says about this.")
    missing = list(dict.fromkeys(missing))[:4]
    if claims:
        status: Status = "partial" if missing or failed else "answered"
        message = ""
    else:
        status = "declined"
        message = "The filings in scope don't answer this. These passages are the closest."
    result = base.model_copy(update={
        "status": status, "message": message, "claims": claims, "not_found": missing,
        "removed": len(failed), "model": writer.credit, "chat_calls": writer.calls,
        "latency_ms": writer.latency_ms, "closest": [] if claims else base.closest,
        "nearest_facts": [] if claims else base.nearest_facts,
    })  # fmt: skip
    if use_cache:
        _save(conn, key, result)
    yield result


def _changes_only(base: AnswerResult, link: ComparisonLink, error: FilingsError) -> AnswerResult:
    """Code has already found every change, so a missing model only costs the summary."""
    reworded = "paragraph was" if link.edited == 1 else "paragraphs were"
    added, removed = ("is" if n == 1 else "are" for n in (link.added, link.removed))
    return base.model_copy(update={
        "status": "changes",
        "resets_at": error.resets_at if isinstance(error, QuotaSpent) else None,
        "message": f"In {link.section}, {link.edited} {reworded} reworded, {link.added} {added}"
        f" new and {link.removed} {removed} gone. The biggest changes come first.",
    })  # fmt: skip


class _Writer:
    """The conversation with the model for one question."""

    def __init__(
        self, gateway: Gateway, purpose: Purpose, ladder: list[str], question: str, scope: Scope,
        bundle: Bundle,
    ) -> None:  # fmt: skip
        self.gateway = gateway
        self.purpose = purpose
        self.ladder = ladder
        self.question = question
        self.scope = scope
        self.bundle = bundle
        self.schema = strict_expand(Draft.model_json_schema())
        self.calls = 0
        self.latency_ms = 0
        self.model: str | None = None
        self.repaired_by: str | None = None
        self.last = ""

    def ask(self, final: bool = False) -> Draft:
        return self._send([], final)

    def repair(self, failed: Sequence[tuple[Claim, Checked]], half: bool = False) -> Draft:
        """Send back only the claims that failed, with the exact reasons."""
        note = ""
        if failed:
            lines = [f"- {claim.text}\n  Problem: {' '.join(c.problems)}" for claim, c in failed]
            note = (
                "These claims failed a check against the evidence:\n" + "\n".join(lines) + "\n\n"
                "Return the JSON object again with only these claims, corrected. Drop a claim if"
                " the evidence can't support it. "
            )
        if half:
            note += (
                "The comparison only covers one filing. Add one claim that says what the other"
                " filing says, with a quote from it. Don't work out a difference yourself. Use"
                " calculations if you quote a number from each filing. "
            )
        note += 'Set action to "answer".'
        first = self.model
        draft = self._send(
            [{"role": "assistant", "content": self.last}, {"role": "user", "content": note}], True
        )
        self.model, self.repaired_by = first, self.model
        return draft

    @property
    def credit(self) -> str | None:
        """Which model wrote the answer. Two, when another one repaired it."""
        if self.model and self.repaired_by and self.repaired_by != self.model:
            return f"{self.model} and {self.repaired_by}"
        return self.model

    def _send(self, extra: list[dict[str, str]], final: bool) -> Draft:
        self.calls += 1
        full, small = (
            [
                {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": describe(self.question, self.scope, self.bundle, n,
                                                     final)},
                *extra,
            ]
            for n in (None, PASSAGES_SMALL)
        )  # fmt: skip
        reply = self.gateway.chat(
            full, self.schema, parse_draft, purpose=self.purpose, small=small,
            models=self._order() if extra else self.ladder,
        )  # fmt: skip
        self.model = reply.model
        self.last = reply.raw
        self.latency_ms += reply.latency_ms
        return reply.value

    def _order(self) -> list[str]:
        """The model that wrote the draft first, then the others if it's busy."""
        return sorted(self.ladder, key=lambda name: name != self.model)


def describe(
    question: str, scope: Scope, bundle: Bundle, limit: int | None, final: bool = False
) -> str:
    """The evidence as the model reads it."""
    parts = [f"Question: {question}", f"Scope: {scope.label}"]
    if bundle.references:
        rows = []
        for key, group in bundle.references.items():
            if len(group) == 1:
                view = fin.view(group[0])
                worked = f" (calculated by code: {view.calculated})" if view.calculated else ""
                rows.append(
                    f"{key}: {view.company} {view.name}, {view.period}: {view.display}{worked}"
                )
            elif change := fin.change(*group):
                old, new = (fin.view(f) for f in group)
                percent = f" ({change.percent})" if change.percent else ""
                rows.append(
                    f"{key}: computed change in {new.company} {new.name}, from {old.period} to"
                    f" {new.period}: {change.difference}{percent}"
                )
        parts.append("Facts:\n" + "\n".join(rows))
    else:
        parts.append("Facts: none supplied. Leave fact_ids empty and quote a passage each time.")
    for key, passage in list(bundle.passages.items())[:limit]:
        end = f"{passage.period_end:%B} {passage.period_end.day}, {passage.period_end.year}"
        kind = "year" if passage.form == "10-K" else "quarter"
        head = (
            f"[{key}] {passage.company} {passage.form}, {kind} ended {end}, {passage.section_title}"
        )
        if note := bundle.notes.get(key):
            head += f". {note}"
        if passage.table_headings:
            head += "\nColumn headings: " + " / ".join(passage.table_headings)
        body = passage.text.replace("<<<", "").replace(">>>", "")
        parts.append(f"{head}\n<<<\n{body}\n>>>")
    if not bundle.passages:
        parts.append("No passages matched.")
    if final:
        parts.append('This is all the evidence. Set action to "answer".')
    return "\n\n".join(parts)


# --- evidence -----------------------------------------------------------------------------


def _gather(
    conn: Conn, question: str, scope: Scope, embedder: QueryEmbedder | None, model: str,
    asked: Asked | None, parts: list[PartFact],
) -> tuple[Bundle, ComparisonLink | None]:  # fmt: skip
    bundle = Bundle(parts=parts)
    link = None
    if scope.kind == "comparison" and scope.topics and len(scope.filings) == 2:
        link = _add_changes(conn, scope, scope.topics[0], bundle)
    if scope.concept:
        _add_facts(conn, scope, scope.concept, bundle, asked, bool(GROWTH.search(question)))
    if link is None or len(bundle.passages) < 4:
        found = search(conn, question, scope, k=PASSAGES, model=model, query_vector=embedder)
        bundle.mode = found.mode
        for passage in found.passages:
            bundle.add_passage(passage)
    return bundle, link


def _add_changes(
    conn: Conn, scope: Scope, topic: str, bundle: Bundle, limit: int = 6
) -> ComparisonLink | None:
    old, new = scope.accessions[0], scope.accessions[-1]
    try:
        found = compare_filings(conn, old, new, topic)
    except FilingsError:
        return None
    for change, side, passage in as_passages(conn, found, limit):
        other = found.old.label if side == "new" else found.new.label
        note = {
            "added": f"Code found no matching text in the {other}",
            "removed": f"Code found no matching text in the {other}",
            "edited": "Earlier wording" if side == "old" else "Later wording of the text before",
        }[change.kind]
        bundle.add_passage(passage, note, one_sided=change.kind != "edited")
    result = found.result
    return ComparisonLink(old=old, new=new, section=topic, edited=result.edited,
                          added=result.added, removed=result.removed)  # fmt: skip


def _figures(held: Sequence[Fact], name: str, filing: Filing, length: Length | None) -> list[Fact]:
    """The figure a filing reports for its own period. When nobody asked for a length: the
    quarter from a 10-Q, the year from a 10-K, or else the year to date that is reported. A
    quarter that was asked for and isn't reported is worked out from longer totals."""
    usual: Length = "year" if filing.form == "10-K" else "quarter"
    found = fin.pick(held, name, filing.period_end, length or usual)
    if not found and length is None:
        found = [f for f in fin.pick(held, name, filing.period_end, None) if f.length != "other"]
    if not found and (length != "quarter" or filing.form == "10-Q"):
        found = [f for f in [fin.work_out(held, name, filing.period_end, length)] if f]
    return found


def _held(
    conn: Conn, filing: Filing, name: str, asked: Asked | None, parts: Sequence[PartFact]
) -> list[list[list[Fact]]]:
    """The figures a question can mean: the whole company's, or those of each part it names."""
    if asked is None:
        return [[fin.load_facts(conn, BY_TICKER[filing.ticker].cik, fin.tags(name))]]
    return asked.among([p for p in parts if p.fact.accession == filing.accession])


def _other_lengths(
    conn: Conn, scope: Scope, asked: Asked | None, parts: Sequence[PartFact]
) -> list[FactView]:
    """What is reported when the length asked for isn't, such as six months, not the quarter."""
    if not scope.concept or not scope.length or len(scope.filings) != 1:
        return []
    filing = scope.filings[0]
    others: list[Fact] = []
    for held in (h for group in _held(conn, filing, scope.concept, asked, parts) for h in group):
        if _figures(held, scope.concept, filing, scope.length):
            return []
        others += fin.pick(held, scope.concept, filing.period_end, None)
    return [fin.view(f) for f in others][:2]


def _add_facts(
    conn: Conn, scope: Scope, name: str, bundle: Bundle, asked: Asked | None = None,
    growth: bool = False,
) -> None:  # fmt: skip
    """The figure for each filing in scope, at that filing's own period end. A part's figure
    comes after the company's, so both are there to tell apart."""
    newest: dict[str, Filing] = {}
    for filing in sorted(scope.filings, key=lambda f: f.period_end):
        newest[filing.ticker] = filing
    chosen = scope.filings if scope.narrowed else list(newest.values())
    series: dict[tuple[str, str], list[Fact]] = {}
    for filing in sorted(chosen, key=lambda f: f.period_end)[-12:]:
        groups = _held(conn, filing, name, None, ())
        groups += _held(conn, filing, name, asked, bundle.parts) if asked else []
        for held in (h for group in groups for h in group):
            for fact in _figures(held, name, filing, scope.length)[:2]:
                bundle.add_fact(fact)
                if growth and len(chosen) == 1 and (before := fin.year_earlier(held, fact)):
                    bundle.add_fact(before)
                    bundle.add_change(before, fact)
                series.setdefault((filing.ticker, fact.part), []).append(fact)
    for line in series.values():
        for old, new in pairwise(line):
            if old.period_end < new.period_end:
                bundle.add_change(old, new)


def _fetch(
    conn: Conn, request: DraftRequest, scope: Scope, bundle: Bundle, link: ComparisonLink | None
) -> None:
    """Run one lookup the model asked for. It can't reach outside the question's scope."""
    narrowed = Scope(
        tickers=scope.tickers, filings=scope.filings, narrowed=scope.narrowed, kind=scope.kind,
        length=scope.length,
    )  # fmt: skip
    if request.ticker in scope.tickers:
        narrowed.tickers = [request.ticker]
        narrowed.filings = [f for f in scope.filings if f.ticker == request.ticker]
    if request.tool == "search" and request.query:
        # Words only: the question's one embedding request is already spent.
        for passage in search(conn, request.query[:300], narrowed, k=4).passages:
            bundle.add_passage(passage)
    elif request.tool == "fact":
        asked = find_part(request.query, bundle.parts)
        if name := (asked and asked.concept) or fin.name_concept(request.query):
            _add_facts(conn, narrowed, name, bundle, asked)
    elif request.tool == "passage" and request.passage_id in bundle.passages:
        near = bundle.passages[request.passage_id]
        bundle.add_passage(
            get_passage(conn, accession=near.accession, section=near.section, start=near.start,
                        end=near.end, around=1200)
        )  # fmt: skip
    elif request.tool == "compare" and link is None and len(narrowed.filings) == 2:
        _add_changes(conn, narrowed, request.query.strip().lower() or "risk factors", bundle, 4)


def _evidence(conn: Conn, scope: Scope, bundle: Bundle) -> Evidence:
    accessions = sorted({p.accession for p in bundle.passages.values()})
    of_parts = [p.fact for p in bundle.parts if p.fact.accession in accessions]
    return Evidence(
        passages=bundle.passages, references=bundle.references,
        filing_facts=(*fin.facts_in_filing(conn, accessions), *of_parts), length=scope.length,
        compares_filings=scope.kind == "comparison", accessions=frozenset(scope.accessions),
        one_sided=frozenset(bundle.one_sided), parts=tuple(bundle.parts),
    )  # fmt: skip


def _split(
    draft: Draft, evidence: Evidence
) -> tuple[list[tuple[Claim, Checked]], list[tuple[Claim, Checked]], list[str]]:
    """Claims that passed, claims that failed, and statements about what isn't there."""
    absent: list[str] = []
    kept: list[tuple[Claim, Checked]] = []
    failed: list[tuple[Claim, Checked]] = []
    for item in draft.claims:
        if not item.text.strip():
            continue
        quotes = tuple(Quote(q.passage_id, q.quote) for q in item.evidence)
        # A figure listed but not written in a quoted claim supports nothing. Leaving it out
        # keeps unrelated proof off the page, and the quotes must still pass every check.
        claim = Claim(item.text.strip(), quotes, () if quotes else tuple(item.fact_ids),
                      tuple((c.earlier, c.later) for c in item.calculations))  # fmt: skip
        if says_absent(claim, evidence):
            rest = without_absence(claim)
            if rest is None:
                absent.append(claim.text)
                continue
            claim = rest
        checked = check(claim, evidence)
        (kept if checked.ok else failed).append((claim, checked))
    return kept, failed, absent


# --- rendering ----------------------------------------------------------------------------


def render(claim: Claim, checked: Checked, bundle: Bundle) -> ClaimView:
    """Put the real figures into the sentence and link each quote to its place."""

    def fill(match: re.Match[str]) -> str:
        if worked := checked.worked.get(match[1]):
            return worked.shown(signed=not (UP.search(claim.text) or DOWN.search(claim.text)))
        group = bundle.references[match[1]]
        if len(group) == 1:
            view = fin.view(group[0])
            stated = (
                f"{group[0].period_end:%B} {group[0].period_end.day}, {group[0].period_end.year}"
            )
            return view.display if stated in claim.text else f"{view.display} ({view.period})"
        change = fin.change(*group)
        if change is None:
            return ""
        return f"{change.difference} ({change.percent})" if change.percent else change.difference

    used = [
        key for key in dict.fromkeys([*REFERENCE.findall(claim.text), *claim.references])
        if key not in checked.worked
    ]  # fmt: skip
    facts = [f for key in used for f in bundle.references[key]]
    quotes = []
    for item in checked.located:
        passage = bundle.passages[item.passage_id]
        quotes.append(quote_view(passage, item.start, item.end, item.text))
    text = REFERENCE.sub(fill, claim.text)
    for worked in checked.worked.values():
        text += f" This is calculated: {worked.how}."
    return ClaimView(
        text=text, quotes=quotes, facts=[fin.view(f) for f in fin.reported(facts)],
        computed=bool(checked.worked) or any(key.startswith("C") for key in used)
        or any(f.worked_out_from for f in facts),
    )  # fmt: skip


def quote_view(passage: Passage, start: int, end: int, text: str) -> QuoteView:
    end_date = f"{passage.period_end:%B} {passage.period_end.day}, {passage.period_end.year}"
    kind = "year" if passage.form == "10-K" else "quarter"
    return QuoteView(
        text=text, ticker=passage.ticker, accession=passage.accession, section=passage.section,
        label=f"{passage.company} {passage.form}, {kind} ended {end_date}",
        section_title=passage.section_title, start=start, end=end, source_url=passage.source_url,
    )  # fmt: skip


def _direct_figure(
    conn: Conn, question: str, scope: Scope, asked: Asked | None, parts: Sequence[PartFact]
) -> AnswerResult | None:
    """A question for one reported figure is answered by the figure. No model involved."""
    name = scope.concept or ""
    filing = scope.filings[0]
    claims: list[ClaimView] = []
    for group in _held(conn, filing, name, asked, parts):
        found = [(h, f[0]) for h in group if (f := _figures(h, name, filing, scope.length))]
        if not found:
            return None  # one of the parts asked about has no such figure
        for held, fact in found:
            before = fin.year_earlier(held, fact) if GROWTH.search(question) else None
            if GROWTH.search(question) and before is None:
                return None
            claims += _state(name, fact, before)
    return AnswerResult(
        status="answered", question=question, scope=scope.label, note=scope.note, claims=claims
    )


def _state(name: str, fact: Fact, before: Fact | None) -> list[ClaimView]:
    """The figure in a sentence, and how it changed when that was asked."""
    view = fin.view(fact)
    verb = "were" if name.endswith("s") and not name.endswith("ss") else "was"
    when = view.period if fact.length == "instant" else f"for the {view.period}"
    owner = f"{view.company}'" if view.company.endswith("s") else f"{view.company}'s"
    # "Intel Foundry" already says whose it is.
    if any(view.part.startswith(alias) for alias in BY_TICKER[view.ticker].aliases):
        owner = ""
    shown = view.display.removesuffix(" per share") if "per share" in name else view.display
    text = f"{owner} {view.name if view.part else name} {verb} {shown} {when}.".strip()
    claims = [ClaimView(text=text, facts=[view])]
    if fact.worked_out_from:
        totals = [fin.view(f) for f in fact.worked_out_from]
        claims = [
            ClaimView(text=f"{text} This is calculated: {view.calculated}.", facts=totals,
                      computed=True),
            ClaimView(text=f"It covers only what the filings tag as \"{fact.label}\".",
                      facts=totals),
        ][: 1 if fact.length == "instant" else 2]  # fmt: skip
    if before and (change := fin.change(before, fact)):
        earlier = fin.view(before)
        percent = f", or {change.percent}" if change.percent else ""
        claims.append(ClaimView(
            text=f"That is a change of {change.difference}{percent} from {earlier.display} for the"
            f" {earlier.period}.", facts=[fin.view(f) for f in fin.reported([before, fact])],
            computed=True,
        ))  # fmt: skip
    return claims


# --- saved answers ------------------------------------------------------------------------


def _cache_key(conn: Conn, question: str, scope: Scope, ladder: Sequence[str]) -> str:
    row = conn.execute(
        "SELECT max(indexed_at)::text, count(*), count(parts_version) FROM filings"
    ).fetchone()
    embedded = conn.execute("SELECT count(*) FROM embeddings").fetchone()
    parts = [
        re.sub(r"\W+", " ", question.lower()).strip(), *sorted(scope.accessions), str(row),
        str(embedded), PROMPT_VERSION, *ladder,
    ]  # fmt: skip
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _load(conn: Conn, key: str) -> AnswerResult | None:
    row = conn.execute("SELECT result FROM answers WHERE cache_key = %s", (key,)).fetchone()
    if row is None:
        return None
    return AnswerResult.model_validate(row[0]).model_copy(update={"from_cache": True})


def _save(conn: Conn, key: str, result: AnswerResult) -> None:
    conn.execute(
        "INSERT INTO answers (cache_key, question, result, model, prompt_version)"
        " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (cache_key) DO NOTHING",
        (key, result.question, result.model_dump_json(), result.model, result.prompt_version),
    )
    conn.commit()
