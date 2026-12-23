"""What changed between the same section of two filings. Code only, no model."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field
from rapidfuzz import fuzz, process

ENGINE_VERSION = "1"
SAME_ENOUGH = 55.0  # rapidfuzz ratio, 0 to 100, for calling two paragraphs the same one
MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
Kind = Literal["edited", "added", "removed"]
Op = Literal["same", "old", "new"]


@dataclass(frozen=True)
class Paragraph:
    start: int
    end: int
    text: str
    key: str


class Piece(BaseModel):
    op: Op
    text: str


class Change(BaseModel):
    kind: Kind
    weight: float = Field(description="Rough count of meaningful words that changed")
    heading: str = Field(description="The nearest heading above, when there is one")
    old_text: str | None = None
    old_start: int | None = None
    old_end: int | None = None
    new_text: str | None = None
    new_start: int | None = None
    new_end: int | None = None
    pieces: list[Piece] = Field(default_factory=list)


class Comparison(BaseModel):
    changes: list[Change]
    unchanged: int
    edited: int
    added: int
    removed: int
    moved: int
    update_only: bool = Field(
        description="The newer section is a short update, so text missing from it isn't removed"
    )


def paragraphs(text: str) -> list[Paragraph]:
    """Prose lines with their offsets. Table rows are left out; figures have their own tool."""
    found: list[Paragraph] = []
    offset = 0
    for line in text.split("\n"):
        body = line.strip()
        if body and " | " not in body and re.search(r"[A-Za-z]{3}", body):
            start = offset + line.index(body)
            end = start + len(body)
            if found and _cut_short(found[-1].text) and not is_heading_text(body):
                start = found.pop().start  # a page break fell in the middle of a paragraph
            whole = text[start:end]
            found.append(Paragraph(start, end, whole, comparable(whole)))
        offset += len(line) + 1
    return found


def comparable(text: str) -> str:
    """The text without what changes every year anyway: dates, page numbers, spacing."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(rf"\b{MONTH}\s+\d{{1,2}},?\s+\d{{4}}\b", "<date>", text)
    text = re.sub(r"\b(?:fiscal (?:year )?)?(?:19|20)\d\d\b", "<year>", text, flags=re.I)
    text = re.sub(r"\b(?:first|second|third|fourth) (?:fiscal )?quarter\b", "<quarter>", text,
                  flags=re.I)  # fmt: skip
    return " ".join(text.lower().split())


def _cut_short(text: str) -> bool:
    return len(text) >= 90 and not re.search(r"[.:;!?][\"'\u201d\u2019)]*$|;?\s(?:and|or)$", text)


def is_heading_text(text: str) -> bool:
    return len(text) < 90 and text[0].isupper() and not text.endswith((".", ";", ",", ":"))


def is_heading(paragraph: Paragraph) -> bool:
    return is_heading_text(paragraph.text)


def compare(old_text: str, new_text: str) -> Comparison:
    old, new = paragraphs(old_text), paragraphs(new_text)
    pairs = _match_exact(old, new)
    unchanged = len(pairs)
    moved = unchanged - _longest_increasing([n for _, n in sorted(pairs.items())])
    edits = _match_edited(old, new, pairs)
    update_only = len(new_text) < 0.5 * len(old_text)
    changes = [_edited(old[o], new[n], _heading_above(new, n)) for o, n in edits.items()]
    # Differences in dates alone were matched above; what's left with no weight is noise.
    changes = [c for c in changes if c.weight >= 1]
    matched_new = {*pairs.values(), *edits.values()}
    matched_old = {*pairs, *edits}
    for i, p in enumerate(new):
        if i not in matched_new and not is_heading(p):
            changes.append(Change(kind="added", weight=_weight(p.text), new_text=p.text,
                                  heading=_heading_above(new, i), new_start=p.start,
                                  new_end=p.end))  # fmt: skip
    if not update_only:
        for i, p in enumerate(old):
            if i not in matched_old and not is_heading(p):
                changes.append(Change(kind="removed", weight=_weight(p.text), old_text=p.text,
                                      heading=_heading_above(old, i), old_start=p.start,
                                      old_end=p.end))  # fmt: skip
    changes.sort(key=lambda c: -c.weight)
    counts = Counter(c.kind for c in changes)
    return Comparison(
        changes=changes, unchanged=unchanged, edited=counts["edited"], added=counts["added"],
        removed=counts["removed"], moved=moved, update_only=update_only,
    )  # fmt: skip


def _match_exact(old: Sequence[Paragraph], new: Sequence[Paragraph]) -> dict[int, int]:
    waiting: dict[str, list[int]] = {}
    for i, p in enumerate(new):
        waiting.setdefault(p.key, []).append(i)
    pairs = {}
    for i, p in enumerate(old):
        if waiting.get(p.key):
            pairs[i] = waiting[p.key].pop(0)
    return pairs


def _match_edited(
    old: Sequence[Paragraph], new: Sequence[Paragraph], done: dict[int, int]
) -> dict[int, int]:
    """Pair the most alike first. Headings are only ever matched exactly."""
    left = [i for i, p in enumerate(old) if i not in done and not is_heading(p)]
    taken = set(done.values())
    right = [i for i, p in enumerate(new) if i not in taken and not is_heading(p)]
    if not left or not right:
        return {}
    scores = process.cdist(
        [old[i].key for i in left], [new[i].key for i in right], scorer=fuzz.ratio,
        score_cutoff=SAME_ENOUGH, workers=1,
    )  # fmt: skip
    pairs: dict[int, int] = {}
    used: set[int] = set()
    for flat in np.argsort(-scores, axis=None):
        row, column = divmod(int(flat), scores.shape[1])
        if scores[row, column] < SAME_ENOUGH:
            break
        if left[row] in pairs or right[column] in used:
            continue
        pairs[left[row]] = right[column]
        used.add(right[column])
    return pairs


STOPWORDS = frozenset(
    "a an and are as at be been by can could for from had has have if in into is it its may might "
    "more not of on or other our such than that the their these they this those to us was we were "
    "which while will with would you your any all also including".split()
)


def _weight(text: str) -> float:
    """Meaningful words, levelling off so one long paragraph doesn't bury everything."""
    words = [w for w in re.findall(r"[a-z]{3,}", comparable(text)) if w not in STOPWORDS]
    return round(min(len(words), 60) + max(0, len(words) - 60) * 0.25, 1)


def _edited(old: Paragraph, new: Paragraph, heading: str) -> Change:
    pieces = word_changes(old.text, new.text)
    gone = " ".join(p.text for p in pieces if p.op == "old")
    come = " ".join(p.text for p in pieces if p.op == "new")
    # A word that only moved within the paragraph appears on both sides and cancels out.
    before, after = Counter(_words(gone)), Counter(_words(come))
    weight = float(sum(((before - after) + (after - before)).values()))
    return Change(
        kind="edited", weight=weight, heading=heading, old_text=old.text, old_start=old.start,
        old_end=old.end, new_text=new.text, new_start=new.start, new_end=new.end, pieces=pieces,
    )  # fmt: skip


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}|\d[\d,.]*%?", comparable(text)) if w not in STOPWORDS]


def word_changes(old: str, new: str) -> list[Piece]:
    """Joining the 'same' and 'new' pieces gives the new text; 'same' and 'old', the old."""
    # A closing space on both keeps words apart when the last one of either is repeated.
    a, b = re.findall(r"\S+\s*", old + " "), re.findall(r"\S+\s*", new + " ")
    plain_a, plain_b = [w.strip() for w in a], [w.strip() for w in b]
    pieces: list[Piece] = []

    def add(op: Op, words: Sequence[str]) -> None:
        text = "".join(words)
        if not text:
            return
        if pieces and pieces[-1].op == op:
            pieces[-1] = Piece(op=op, text=pieces[-1].text + text)
        else:
            pieces.append(Piece(op=op, text=text))

    for tag, a1, a2, b1, b2 in SequenceMatcher(
        None, plain_a, plain_b, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            add("same", b[b1:b2])
        else:
            add("old", a[a1:a2])
            add("new", b[b1:b2])
    return pieces


def _heading_above(items: Sequence[Paragraph], index: int) -> str:
    for i in range(index - 1, max(-1, index - 40), -1):
        if is_heading(items[i]):
            return items[i].text
    return ""


def _longest_increasing(values: Sequence[int]) -> int:
    from bisect import bisect_left

    tails: list[int] = []
    for value in values:
        at = bisect_left(tails, value)
        tails[at : at + 1] = [value]
    return len(tails)
