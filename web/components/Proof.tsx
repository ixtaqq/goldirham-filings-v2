"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { excerpt, tableOf } from "@/lib/excerpt";
import { capital, day, edgar, evidenceQuery } from "@/lib/format";
import type { ClaimView, Evidence, FactView, QuoteView } from "@/lib/types";
import { FilingText } from "./FilingText";
import { Icon } from "./Icon";
import { Words } from "./Words";

/** The words or figures one sentence rests on. */
export function Proof({ claim }: { claim: ClaimView }) {
  return (
    <>
      {claim.quotes.map((quote) => (
        <Quote key={`${quote.accession}${quote.section}${quote.start}`} quote={quote} />
      ))}
      {statements(claim.facts).map((facts) => (
        <Statement key={facts[0].accession + facts[0].name} facts={facts} marked />
      ))}
      {claim.computed && (
        <p className="small">
          Calculated from the {claim.facts.length ? "reported figures" : "quoted numbers"} above.
        </p>
      )}
    </>
  );
}

function Quote({ quote }: { quote: QuoteView }) {
  const [around, setAround] = useState<Evidence | null>(null);
  const [state, setState] = useState<"closed" | "loading" | "open" | "failed">("closed");
  const page = useRef<HTMLElement>(null);
  const held = useRef<number | null>(null);
  const open = state === "open" && around !== null;

  // Text appears above the quote as well as below it. Scroll by the difference, so the marked
  // words stay exactly where the reader was looking.
  useLayoutEffect(() => {
    const before = held.current;
    held.current = null;
    const now = page.current?.querySelector("mark")?.getBoundingClientRect().top;
    if (before !== null && now !== undefined) scrollBy({ top: now - before, behavior: "instant" });
  }, [open]);

  function turn(next: typeof state) {
    held.current = page.current?.querySelector("mark")?.getBoundingClientRect().top ?? null;
    setState(next);
  }

  async function toggle() {
    if (state === "open") return turn("closed");
    if (around) return turn("open");
    setState("loading");
    try {
      setAround(await surroundings(quote));
      turn("open");
    } catch {
      setState("failed");
    }
  }

  // A row of numbers means nothing without its column headings, so its table comes with it. If
  // that doesn't load, the quoted row still stands.
  useEffect(() => {
    if (!quote.text.includes(" | ")) return;
    let gone = false;
    surroundings(quote)
      .then((evidence) => gone || setAround(evidence))
      .catch(() => {});
    return () => {
      gone = true;
    };
  }, [quote]);
  const table = around && quote.text.includes(" | ") ? tableOf(around) : null;

  return (
    <figure className="sheet drawn" ref={page}>
      <div className="running">
        <span>{quote.label}</span>
        <span>{quote.section_title}</span>
      </div>
      <blockquote className={open || table ? "around" : undefined}>
        {open ? (
          <FilingText {...excerpt(around)} />
        ) : (
          <FilingText {...(table ?? { text: quote.text, to: quote.text.length })} />
        )}
      </blockquote>
      <figcaption>
        <button type="button" className="link" onClick={toggle} aria-expanded={open}>
          {open ? "Hide the text around it" : "Show the text around it"}
        </button>
        <Edgar url={quote.source_url} />
        <span role="status">
          {state === "loading" && "Loading"}
          {state === "failed" && "That text didn't load. Try again."}
        </span>
      </figcaption>
    </figure>
  );
}

async function surroundings(quote: QuoteView): Promise<Evidence> {
  const reply = await fetch(`/api/evidence?${evidenceQuery(quote)}`);
  if (!reply.ok) throw new Error();
  return reply.json();
}

export function Edgar({ url }: { url: string }) {
  return (
    <a href={edgar(url)}>
      Open the filing on EDGAR
      <Icon name="out" />
    </a>
  );
}

type Facts = [FactView, ...FactView[]];

/** Two periods of one figure from one filing share a page, side by side, as they do in print. */
export function statements(facts: FactView[]): Facts[] {
  const found: Facts[] = [];
  for (const fact of facts) {
    const same = found.find(
      ([first]) => first.accession === fact.accession && first.name === fact.name,
    );
    if (same) same.push(fact);
    else found.push([fact]);
  }
  return found;
}

export function Statement({ facts, marked = false }: { facts: Facts; marked?: boolean }) {
  const [fact] = facts;
  return (
    <figure className="sheet drawn">
      <div className="running">
        <span>
          {fact.company} {fact.form}
        </span>
        <span>Filed {day(fact.filed)}</span>
      </div>
      <div className="print">
        <table className="statement">
          <thead>
            <tr>
              <td />
              {facts.map(({ period }) => (
                <th key={period} scope="col">
                  {capital(period)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{capital(fact.name)}</th>
              {facts.map(({ period, display }) => (
                <td key={period}>{marked ? <mark>{display}</mark> : display}</td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <figcaption>
        <p>
          <Words>{`Reported by ${fact.company} in its ${fact.form}, tagged ${fact.concept}`}</Words>
        </p>
        <Edgar url={fact.source_url} />
      </figcaption>
    </figure>
  );
}
