import { blocks } from "./print";
import type { Evidence } from "./types";

/** The API cuts a passage at a fixed number of characters. This drops the broken word or table
 *  row at each end, and says where the filing goes on. It never touches the quoted words. */
export function excerpt({ passage, quote_start: from, quote_end: to }: Evidence) {
  const { text } = passage;
  let start = 0;
  let end = text.length;
  if (passage.start > 0) {
    const line = text.indexOf("\n");
    const row = line >= 0 && text.slice(0, line).includes(" | ");
    const gap = row ? line : text.search(/\s/);
    if (gap >= 0 && gap < from) start = gap + 1;
  }
  if (!/[.!?]\s*$/.test(text)) {
    const line = text.lastIndexOf("\n");
    const gap = text.slice(line + 1).includes(" | ") ? line : text.lastIndexOf(" ");
    if (gap >= to) end = gap;
  }
  return {
    text: text.slice(start, end),
    from: from - start,
    to: to - start,
    before: passage.start > 0,
    after: end < text.length,
  };
}

/** The one table that holds the quoted words, with nothing before or after it. */
export function tableOf(evidence: Evidence) {
  const { text, from, to } = excerpt(evidence);
  for (const block of blocks(text)) {
    if (!("rows" in block)) continue;
    const start = block.rows[0]?.[0]?.start ?? 0;
    const end = block.rows.at(-1)?.at(-1)?.end ?? 0;
    if (start <= from && to <= end) {
      return { text: text.slice(start, end), from: from - start, to: to - start };
    }
  }
  return null;
}
