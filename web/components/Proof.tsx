"use client";

import { useState } from "react";
import { edgar, evidenceLink } from "@/lib/format";
import type { ClaimView, Evidence, FactView, QuoteView } from "@/lib/types";

/** One sentence, beside the words or figures it rests on. */
export function Claim({ claim }: { claim: ClaimView }) {
  return (
    <li className="claim">
      <p>{claim.text}</p>
      <div className="proof">
        {claim.quotes.map((quote) => (
          <Quote key={`${quote.accession}${quote.start}`} quote={quote} />
        ))}
        {claim.facts.map((fact) => (
          <Figure key={fact.concept + fact.accession + fact.period} fact={fact} />
        ))}
        {claim.computed && (
          <p className="small">The change was computed from the two reported figures above.</p>
        )}
      </div>
    </li>
  );
}

function Quote({ quote }: { quote: QuoteView }) {
  const [around, setAround] = useState<Evidence | null>(null);
  const [state, setState] = useState<"closed" | "loading" | "open" | "failed">("closed");

  async function toggle() {
    if (state === "open") return setState("closed");
    if (around) return setState("open");
    setState("loading");
    try {
      const reply = await fetch(`/api${evidenceLink(quote)}`);
      if (!reply.ok) throw new Error();
      setAround(await reply.json());
      setState("open");
    } catch {
      setState("failed");
    }
  }

  const open = state === "open" && around;
  return (
    <figure className="sheet">
      <blockquote>
        {open && <span className="near">{around.passage.text.slice(0, around.quote_start)}</span>}
        <mark>{quote.text}</mark>
        {open && <span className="near">{around.passage.text.slice(around.quote_end)}</span>}
      </blockquote>
      <figcaption>
        <span>
          {quote.label}, {quote.section_title}
        </span>
        <button className="link" onClick={toggle} aria-expanded={state === "open"}>
          {state === "open" ? "Hide the text around it" : "Show the text around it"}
        </button>
        <a href={edgar(quote.source_url)}>Open the filing on EDGAR</a>
        <span role="status">
          {state === "loading" && "Loading"}
          {state === "failed" && "That text didn't load. Try again."}
        </span>
      </figcaption>
    </figure>
  );
}

export function Figure({ fact }: { fact: FactView }) {
  const period = fact.period.charAt(0).toUpperCase() + fact.period.slice(1);
  const name = fact.name.charAt(0).toUpperCase() + fact.name.slice(1);
  return (
    <figure className="sheet">
      <div className="figure">
        <p className="column">{period}</p>
        <p className="row">
          <span>{name}</span>
          <mark>{fact.display}</mark>
        </p>
      </div>
      <figcaption>
        <span>
          Reported by {fact.company} in its {fact.form}, tagged {fact.concept}
        </span>
        <a href={edgar(fact.source_url)}>Open the filing on EDGAR</a>
      </figcaption>
    </figure>
  );
}
