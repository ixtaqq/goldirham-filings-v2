export type Cell = { start: number; end: number };
export type Row = Cell[];
export type Block = { line: Cell } | { rows: Row[] };

/** Splits filing text into paragraphs and tables. Everything is a position in the text, so the
 *  quoted words can be marked wherever they fall. */
export function blocks(text: string): Block[] {
  const lines: Cell[] = [];
  for (let start = 0; start <= text.length; ) {
    const stop = text.indexOf("\n", start);
    const end = stop < 0 ? text.length : stop;
    if (text.slice(start, end).trim()) lines.push({ start, end });
    start = end + 1;
  }
  const tabular = lines.map((line) => text.slice(line.start, line.end).includes(" | "));
  const found: Block[] = [];
  let rows: Row[] | null = null;
  lines.forEach((line, n) => {
    // A short label between two rows, such as "($ in millions)", belongs to the table.
    const label = rows !== null && tabular.slice(n, n + 3).includes(true) && line.end - line.start < 90;
    if (tabular[n] || label) {
      if (!rows) found.push({ rows: (rows = []) });
      rows.push(cells(text, line));
    } else {
      rows = null;
      found.push({ line });
    }
  });
  return found;
}

/** The cells of one row. A lone "$" joins the number after it, and "%" or ")" the one before. */
function cells(text: string, line: Cell): Row {
  const row: Row = [];
  let start = line.start;
  let joined: number | null = null;
  while (start <= line.end) {
    const bar = text.indexOf(" | ", start);
    const end = bar < 0 || bar >= line.end ? line.end : bar;
    const value = text.slice(start, end).trim();
    const last = row.at(-1);
    if (/^\(?\$\s?\(?$/.test(value) || value === "(") {
      joined ??= start;
    } else if (/^[)%\s]+$/.test(value) && last) {
      last.end = end;
    } else {
      row.push({ start: joined ?? start, end });
      joined = null;
    }
    start = end + 3;
  }
  if (joined !== null) row.push({ start: joined, end: line.end });
  return row;
}
