"""Split a section into passages. Always true: section.text[start:end] == chunk text."""

from dataclasses import dataclass

TARGET = 1800  # characters, about 500 tokens of filing prose
HARD_LIMIT = 3200


@dataclass(frozen=True)
class Chunk:
    start: int
    end: int
    text: str


def chunk_section(text: str, target: int = TARGET, limit: int = HARD_LIMIT) -> list[Chunk]:
    """Whole lines are packed up to `target`. A table row is never cut, and a table that
    continues into a new chunk starts with the rows that name its columns."""
    chunks: list[Chunk] = []
    start: int | None = None
    end = 0
    offset = 0
    for line in text.split("\n"):
        line_end = offset + len(line)
        if line.strip():
            if start is not None and line_end - start > target and end - start >= target // 3:
                chunks.append(_make(text, start, end))
                start = None
            if start is None:
                start = offset
            while line_end - start > limit:
                cut = _cut(text, start, start + limit)
                chunks.append(_make(text, start, cut))
                start = cut
            end = line_end
        offset = line_end + 1
    if start is not None and end > start:
        chunks.append(_make(text, start, end))
    return [c for c in chunks if c.text.strip()]


def _make(text: str, start: int, end: int) -> Chunk:
    raw = text[start:end]
    lead = len(raw) - len(raw.lstrip())
    trail = len(raw) - len(raw.rstrip())
    return Chunk(start + lead, end - trail, text[start + lead : end - trail])


def _cut(text: str, start: int, limit: int) -> int:
    """The last sentence end, then the last space, then the limit itself."""
    window = text[start:limit]
    sentence = max(window.rfind(". "), window.rfind("; "))
    if sentence > len(window) // 2:
        return start + sentence + 2
    space = window.rfind(" ")
    return start + space + 1 if space > len(window) // 2 else limit


def table_headings(section_text: str, start: int, lookback: int = 40) -> list[str]:
    """When a chunk begins inside a table, the lines above it that name the columns."""
    from filings.parse import PERIOD_HEADING

    first_line = section_text[start:].split("\n", 1)[0]
    if " | " not in first_line:
        return []
    above = section_text[:start].split("\n")[-lookback:]
    found: list[str] = []
    for line in reversed(above):
        is_row = " | " in line and any(ch.isdigit() for ch in line)
        if line.strip() and PERIOD_HEADING.search(line) and len(line) < 200:
            found.append(line)
        elif found or (line.strip() and not is_row and len(line) > 200):
            break
    return list(reversed(found))


def context_line(company: str, form: str, period_end: str, title: str) -> str:
    """Put before a chunk when embedding it. Neighbouring filings are nearly identical."""
    kind = "year" if form == "10-K" else "quarter"
    return f"{company} | {form} | {kind} ended {period_end} | {title}"
