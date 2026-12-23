"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { KINDS } from "@/lib/compare";
import { day } from "@/lib/format";
import type { Change, FilingComparison, FilingInfo, Piece } from "@/lib/types";
import { FilingLink } from "./FilingLink";

type Found = Pick<FilingComparison, "old" | "new" | "old_section" | "new_section">;

export function Changes({ changes, found }: { changes: Change[]; found: Found }) {
  const [view, setView] = useState<"together" | "sides">("together");
  return (
    <>
      <div className="switch" role="radiogroup" aria-label="How to show the wording">
        {(
          [
            ["together", "In one text"],
            ["sides", "Side by side"],
          ] as const
        ).map(([value, name]) => (
          <label key={value}>
            <input
              type="radio"
              name="view"
              checked={view === value}
              onChange={() => setView(value)}
            />
            <span>{name}</span>
          </label>
        ))}
      </div>
      <p className="key small">
        <del>Struck out</del> was in the earlier filing only. <ins>Underlined</ins> is in the later
        filing only.
      </p>
      <ol className="changes">
        {changes.map((change) => (
          <li key={`${change.old_start}-${change.new_start}`}>
            <h3>
              <span className={`kind ${change.kind}`}>{KINDS[change.kind]}</span>
              {change.heading && <span>in “{change.heading.slice(0, 90)}”</span>}
            </h3>
            {view === "together" ? (
              <Together change={change} found={found} />
            ) : (
              <Sides change={change} found={found} />
            )}
          </li>
        ))}
      </ol>
    </>
  );
}

function piecesOf(change: Change): Piece[] {
  if (change.pieces.length > 0) return change.pieces;
  return [
    ...(change.old_text !== null ? [{ op: "old", text: change.old_text } as const] : []),
    ...(change.new_text !== null ? [{ op: "new", text: change.new_text } as const] : []),
  ];
}

/** Both wordings in one text. Long stretches that didn't change are folded away, because they
 *  aren't what the reader came for. */
function Together({ change, found }: { change: Change; found: Found }) {
  const [whole, setWhole] = useState(false);
  const sheet = useDrawnOnSight();
  const all = piecesOf(change);
  return (
    <figure className="sheet redline" ref={sheet}>
      <blockquote className="print">
        {all.map((piece, n) => {
          if (piece.op === "old") return <del key={n}>{piece.text}</del>;
          if (piece.op === "new") return <ins key={n}>{piece.text}</ins>;
          const fold = whole ? null : folded(piece.text, n === 0, n === all.length - 1);
          if (!fold) return <Fragment key={n}>{piece.text}</Fragment>;
          return (
            <Fragment key={n}>
              {fold.head}
              <button type="button" className="fold" onClick={() => setWhole(true)}>
                <span aria-hidden="true">…</span>
                <span className="hush">Show the unchanged words here</span>
              </button>
              {fold.tail}
            </Fragment>
          );
        })}
      </blockquote>
      <figcaption>
        {change.old_text !== null && (
          <FilingLink place={place(found.old, found.old_section, change.old_start, change.old_end)}>
            Read the earlier version
          </FilingLink>
        )}
        {change.new_text !== null && (
          <FilingLink place={place(found.new, found.new_section, change.new_start, change.new_end)}>
            Read the later version
          </FilingLink>
        )}
      </figcaption>
    </figure>
  );
}

const KEEP = 90;

function folded(text: string, first: boolean, last: boolean) {
  if (text.length < KEEP * 3) return null;
  const head = first ? "" : text.slice(0, text.indexOf(" ", KEEP) + 1);
  const tail = last ? "" : text.slice(text.lastIndexOf(" ", text.length - KEEP));
  return { head, tail };
}

function Sides({ change, found }: { change: Change; found: Found }) {
  const pieces = piecesOf(change);
  const side = (op: "old" | "new") =>
    pieces.map((piece, n) =>
      piece.op === "same" ? (
        piece.text
      ) : piece.op !== op ? null : op === "old" ? (
        <del key={n}>{piece.text}</del>
      ) : (
        <ins key={n}>{piece.text}</ins>
      ),
    );
  return (
    <div className="sides">
      {change.old_text !== null && (
        <figure className="sheet redline">
          <Running filing={found.old} name="Earlier" />
          <blockquote className="print">{side("old")}</blockquote>
          <figcaption>
            <FilingLink place={place(found.old, found.old_section, change.old_start, change.old_end)}>
              Read in the filing
            </FilingLink>
          </figcaption>
        </figure>
      )}
      {change.new_text !== null && (
        <figure className="sheet redline later">
          <Running filing={found.new} name="Later" />
          <blockquote className="print">{side("new")}</blockquote>
          <figcaption>
            <FilingLink place={place(found.new, found.new_section, change.new_start, change.new_end)}>
              Read in the filing
            </FilingLink>
          </figcaption>
        </figure>
      )}
    </div>
  );
}

function Running({ filing, name }: { filing: FilingInfo; name: string }) {
  return (
    <div className="running">
      <span>
        {filing.form}, {day(filing.period_end)}
      </span>
      <span>{name}</span>
    </div>
  );
}

function place(filing: FilingInfo, section: string, start: number | null, end: number | null) {
  return { accession: filing.accession, section, start: start ?? 0, end: end ?? 1 };
}

/** Changes further down the page are marked up as the reader reaches them. They are fully marked
 *  from the start for anyone without scripts, or with motion turned down. */
function useDrawnOnSight() {
  const sheet = useRef<HTMLElement>(null);
  useEffect(() => {
    const page = sheet.current;
    if (!page || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (page.getBoundingClientRect().top < innerHeight) return;
    page.dataset.waiting = "";
    const seen = new IntersectionObserver(
      ([entry]) => {
        if (!entry?.isIntersecting) return;
        delete page.dataset.waiting;
        seen.disconnect();
      },
      { rootMargin: "0px 0px -22% 0px" },
    );
    seen.observe(page);
    return () => {
      seen.disconnect();
      delete page.dataset.waiting;
    };
  }, []);
  return sheet;
}
