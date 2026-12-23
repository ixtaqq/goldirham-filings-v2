import type { ReactNode } from "react";
import { blocks, type Cell, type Row } from "@/lib/print";

type Props = {
  text: string;
  from?: number;
  to?: number;
  /** An id for the first marked words, so a link can open the page at them. */
  id?: string;
  /** Whether the filing goes on past either end. */
  before?: boolean;
  after?: boolean;
};

/** Filing text, with the characters from `from` to `to` marked. Tables arrive as lines of cells
 *  joined with " | ". They are shown as rows and columns, because that is what the filing has. */
export function FilingText({ text, from = 0, to = 0, id, before, after }: Props) {
  const show = (cell: Cell, clean = asIs) => pieces({ text, from, to, id }, cell, clean);
  return (
    <div className="print">
      {before && <Cut />}
      {blocks(text).map((block, n) =>
        "line" in block ? (
          <span className="line" key={n}>
            {show(block.line)}
          </span>
        ) : (
          <Table key={n} rows={block.rows} show={(cell) => show(cell, withoutBars)} />
        ),
      )}
      {after && <Cut />}
    </div>
  );
}

function Cut() {
  return (
    <span className="line near cut" aria-hidden="true">
      …
    </span>
  );
}

function Table({ rows, show }: { rows: Row[]; show: (cell: Cell) => ReactNode }) {
  const width = Math.max(...rows.map((row) => row.length));
  const firstFull = rows.findIndex((row) => row.length === width);
  return (
    <div className="rows" tabIndex={0} role="region" aria-label="Table from the filing">
      <table>
        <tbody>
          {rows.map((row, n) => {
            // A row is only lined up with the columns when its cells can't belong anywhere else:
            // a full row, or headings above the first full row that leave just the corner empty.
            if (row.length === width && width > 1) {
              return (
                <tr key={n}>
                  {row.map((cell, column) =>
                    column === 0 ? (
                      <th key={column} scope="row">
                        {show(cell)}
                      </th>
                    ) : (
                      <td key={column}>{show(cell)}</td>
                    ),
                  )}
                </tr>
              );
            }
            if (row.length === width - 1 && row.length > 1 && n < firstFull) {
              return (
                <tr key={n}>
                  <td />
                  {row.map((cell, column) => (
                    <td key={column}>{show(cell)}</td>
                  ))}
                </tr>
              );
            }
            return (
              <tr key={n}>
                <td className="loose" colSpan={width}>
                  {row.map((cell, column) => (
                    <span key={column}>{show(cell)}</span>
                  ))}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const asIs = (part: string) => part;
/** The bars between cells come from reading the filing, not from the filing. */
const withoutBars = (part: string) => part.replace(/\s*\|\s*/g, "");

function pieces(
  { text, from, to, id }: { text: string; from: number; to: number; id: string | undefined },
  { start, end }: Cell,
  clean: (part: string) => string,
): ReactNode {
  const part = (first: number, last: number) => clean(text.slice(first, last));
  const a = Math.min(Math.max(from, start), end);
  const b = Math.min(Math.max(to, start), end);
  if (from >= to) return part(start, end);
  if (a >= b) return <span className="near">{part(start, end)}</span>;
  return (
    <>
      {start < a && <span className="near">{part(start, a)}</span>}
      <mark id={a === from ? id : undefined}>{part(a, b)}</mark>
      {b < end && <span className="near">{part(b, end)}</span>}
    </>
  );
}
