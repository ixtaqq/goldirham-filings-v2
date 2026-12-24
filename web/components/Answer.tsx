"use client";

import Link from "next/link";
import { type MouseEvent, useId, useLayoutEffect, useRef, useState, ViewTransition } from "react";
import { pageName, passageLabel } from "@/lib/format";
import type { AnswerResult, ClaimView, Passage } from "@/lib/types";
import { FilingLink } from "./FilingLink";
import { FilingText } from "./FilingText";
import { Edgar, Proof, Statement, statements } from "./Proof";
import { Thread } from "./Thread";
import { Words } from "./Words";

const HEADINGS: Partial<Record<AnswerResult["status"], string>> = {
  declined: "The filings don't answer this",
  needs_company: "Which company?",
  changes: "What changed, without an AI summary",
  quota: "Today's free AI answers are used up",
  unavailable: "The AI models aren't responding",
};

type Props = {
  result: AnswerResult;
  canConnect: boolean;
  example?: boolean;
  companies: string[];
  onAsk: (question: string) => void;
};

export function Answer({ result, canConnect, example = false, companies, onAsk }: Props) {
  const firstWithProof = result.claims.findIndex(hasProof);
  const [open, setOpen] = useState<number | null>(firstWithProof < 0 ? null : firstWithProof);
  const held = useRef<{ button: Element; top: number } | null>(null);
  const refused = result.status === "declined" && result.removed > 0;
  const heading = refused ? "The AI model's answer failed our checks" : HEADINGS[result.status];
  const answered = result.claims.length > 0;

  // On a phone, opening one page closes the one above it. Scroll by the difference, so the
  // sentence that was pressed doesn't jump.
  useLayoutEffect(() => {
    const was = held.current;
    held.current = null;
    if (!was) return;
    scrollBy({ top: was.button.getBoundingClientRect().top - was.top, behavior: "instant" });
  }, [open]);

  function turnTo(n: number, button: Element) {
    held.current = { button, top: button.getBoundingClientRect().top };
    setOpen(open === n ? null : n);
  }

  const closest = <Closest result={result} />;
  return (
    <section
      className="answer"
      aria-labelledby="question"
      style={{ "--rows": result.claims.length + 2 } as React.CSSProperties}
    >
      <div className={heading ? "asked no-answer" : "asked"}>
        {example && <span className="tag">Example</span>}
        {result.status === "partial" && <span className="tag">Partly answered</span>}
        <h2 id="question" tabIndex={-1}>
          <Words>{result.question}</Words>
        </h2>
        {heading && (
          <State
            heading={heading}
            result={result}
            canConnect={canConnect}
            companies={companies}
            onAsk={onAsk}
          />
        )}
      </div>
      {answered && (
        <ol className="claims">
          {result.claims.map((claim, n) => (
            <Claim
              key={n}
              claim={claim}
              open={open === n}
              onTurn={(button) => turnTo(n, button)}
            />
          ))}
        </ol>
      )}
      {!answered && closest}
      <div className="tail">
        {result.not_found.length > 0 && (
          <div className="gap">
            <h3>Not found in these filings</h3>
            <ul className="bullets">
              {result.not_found.map((item) => (
                <li key={item}>
                  <Words>{item}</Words>
                </li>
              ))}
            </ul>
          </div>
        )}
        {result.removed > 0 && answered && (
          <p className="small">
            {result.removed === 1 ? "One drafted sentence was" : `${result.removed} drafted sentences were`}{" "}
            left out because the quote or a number didn&apos;t check out.
          </p>
        )}
        {result.comparison && (
          <p>
            <Link
              className="go"
              href={`/compare?${new URLSearchParams({
                old: result.comparison.old,
                new: result.comparison.new,
                section: result.comparison.section,
              })}`}
            >
              See every change between these two filings
            </Link>
          </p>
        )}
        {answered && closest}
        <div className="facts">
          {result.scope && (
            <p>
              Looked in: <Words>{result.scope}</Words>.
            </p>
          )}
          {result.search_mode === "keyword" && (
            <p>Keyword search only, so other wordings may be missed.</p>
          )}
          {answered && result.model && (
            <p>
              Written by {result.model.replace(/\b(openrouter|groq):/g, "").replaceAll(":free", "")},
              with every quote and number checked by code.
            </p>
          )}
          {answered && !result.model && (
            <p>Taken straight from reported figures, with no AI model.</p>
          )}
          <p>Not investment advice.</p>
        </div>
      </div>
      <Thread tied={open} />
    </section>
  );
}

function hasProof(claim: ClaimView) {
  return claim.quotes.length + claim.facts.length > 0;
}

/** One sentence, and the page that proves it. */
function Claim({
  claim,
  open,
  onTurn,
}: {
  claim: ClaimView;
  open: boolean;
  onTurn: (button: Element) => void;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const proof = hasProof(claim);
  const [seen, setSeen] = useState(open);
  if (open && !seen) setSeen(true);

  // The whole sentence is a target for a mouse or a thumb. The button below it is the real
  // control. A reader who is selecting text isn't pressing anything.
  function press(event: MouseEvent) {
    if (!proof || !button.current || getSelection()?.toString()) return;
    event.preventDefault();
    onTurn(button.current);
  }

  return (
    <li className="claim" data-open={open || undefined}>
      <div className="words" data-proof={proof || undefined}>
        <p id={`${id}-said`} onClick={press}>
          <Words>{claim.text}</Words>
        </p>
        {proof && (
          <button
            ref={button}
            type="button"
            className="see"
            aria-expanded={open}
            aria-controls={`${id}-proof`}
            aria-describedby={`${id}-said`}
            onClick={(event) => onTurn(event.currentTarget)}
          >
            <span className="knot" />
            <span>{claim.quotes.length > 0 ? "See the exact words" : "See the reported figure"}</span>
          </button>
        )}
      </div>
      {proof && (
        <div className="proof" id={`${id}-proof`} hidden={!open}>
          {seen && <Proof claim={claim} />}
        </div>
      )}
    </li>
  );
}

function State({
  heading,
  result,
  canConnect,
  companies,
  onAsk,
}: Pick<Props, "result" | "canConnect" | "companies" | "onAsk"> & { heading: string }) {
  const { status, resets_at: resets } = result;
  return (
    <div className="state">
      <strong>{heading}</strong>
      {status === "needs_company" && companies.length > 0 ? (
        <>
          <p>These filings cover {companies.length} companies. Choose one to ask about.</p>
          <div className="chips">
            {companies.map((name) => (
              <button
                key={name}
                type="button"
                className="chip"
                onClick={() => onAsk(`${name}: ${result.question}`)}
              >
                {name}
              </button>
            ))}
          </div>
        </>
      ) : (
        <p>
          <Words>{result.message}</Words>
        </p>
      )}
      {status === "quota" && resets && (
        <p>
          New answers start again at{" "}
          <time dateTime={resets} suppressHydrationWarning>
            {clock(resets)}
          </time>{" "}
          your time.
        </p>
      )}
      {status === "quota" && canConnect && (
        <p>
          <a href="/api/connect">Connect your own free OpenRouter account</a> to use its daily
          answers instead. We keep the key in your browser, encrypted, for eight hours.
        </p>
      )}
      {(status === "unavailable" || status === "quota") && (
        <div className="still">
          {status === "unavailable" && (
            <button type="button" className="go" onClick={() => onAsk(result.question)}>
              Ask again
            </button>
          )}
          <Link className="quiet" href="/compare">
            Compare two filings
          </Link>
        </div>
      )}
    </div>
  );
}

export function clock(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/** What the filings do hold when they don't answer. It isn't proof of anything, so no gold. */
function Closest({ result }: { result: AnswerResult }) {
  const { nearest_facts: facts, closest: passages, nearest_filings: filings } = result;
  if (facts.length + passages.length + filings.length === 0) return null;
  return (
    <div className="closest">
      {facts.length > 0 && <h3>What it does report</h3>}
      {statements(facts).map((group) => (
        <Statement key={group[0].accession + group[0].name + group[0].period} facts={group} />
      ))}
      {passages.length > 0 && (
        <h3>{result.status === "changes" ? "The biggest changes" : "Closest passages"}</h3>
      )}
      {passages.map((passage) => (
        <PassagePage key={passage.accession + passage.section + passage.start} passage={passage} />
      ))}
      {filings.length > 0 && <h3>{filings.length === 1 ? "Closest filing" : "Closest filings"}</h3>}
      {filings.map((filing) => (
        <p className="filing" key={filing.accession}>
          <Words>{filing.label}</Words>
        </p>
      ))}
    </div>
  );
}

function PassagePage({ passage }: { passage: Passage }) {
  return (
    <ViewTransition name={pageName(passage)} share="paper" default="none">
      <figure className="sheet">
        <div className="running">
          <span>{passageLabel(passage)}</span>
          <span>{passage.section_title}</span>
        </div>
        <blockquote>
          <FilingText text={opening(passage.text)} />
        </blockquote>
        <figcaption>
          <FilingLink place={passage}>Read this passage</FilingLink>
          <Edgar url={passage.source_url} />
        </figcaption>
      </figure>
    </ViewTransition>
  );
}

/** The first few lines. It stops between table rows, never inside one. */
function opening(text: string): string {
  if (text.length <= 420) return text;
  const cut = text.slice(0, 420);
  const line = cut.slice(cut.lastIndexOf("\n") + 1);
  if (line.includes(" | ") && cut.includes("\n")) return cut.slice(0, cut.lastIndexOf("\n"));
  return `${cut.slice(0, cut.lastIndexOf(" ")).trimEnd()}…`;
}
