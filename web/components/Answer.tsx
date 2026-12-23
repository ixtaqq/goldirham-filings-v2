import { day, edgar, evidenceLink } from "@/lib/format";
import type { AnswerResult, Passage } from "@/lib/types";
import { Claim, Figure } from "./Proof";

const HEADINGS: Partial<Record<AnswerResult["status"], string>> = {
  declined: "The filings don't answer this",
  needs_company: "Which company?",
  changes: "What changed, without an AI summary",
  quota: "Today's free AI answers are used up",
  unavailable: "The AI models aren't responding",
};

export function Answer({ result, canConnect }: { result: AnswerResult; canConnect: boolean }) {
  const heading = HEADINGS[result.status];
  const changes = result.comparison && {
    old: result.comparison.old,
    new: result.comparison.new,
    section: result.comparison.section,
  };
  return (
    <section className="answer" aria-labelledby="question">
      <h2 id="question" tabIndex={-1}>
        {result.question}
      </h2>
      {heading && (
        <div className="notice">
          <strong>{heading}</strong>
          <p>{result.message}</p>
          {result.status === "quota" && result.resets_at && (
            <p>
              New answers start again at{" "}
              <time dateTime={result.resets_at} suppressHydrationWarning>
                {new Date(result.resets_at).toLocaleTimeString([], {
                  hour: "numeric",
                  minute: "2-digit",
                })}
              </time>{" "}
              your time.
            </p>
          )}
          {result.status === "quota" && canConnect && (
            <p>
              <a href="/api/connect">Connect your own free OpenRouter account</a> to use its daily
              answers instead. We keep the key in your browser, encrypted, for eight hours.
            </p>
          )}
        </div>
      )}
      <ol className="claims">
        {result.claims.map((claim) => (
          <Claim key={claim.text} claim={claim} />
        ))}
      </ol>
      {result.not_found.length > 0 && (
        <div className="notice">
          <strong>Not found in these filings</strong>
          <ul>
            {result.not_found.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      {result.removed > 0 && result.claims.length > 0 && (
        <p className="small">
          {result.removed === 1 ? "One drafted sentence was" : `${result.removed} drafted sentences were`}{" "}
          left out because the quote or a number didn&apos;t check out.
        </p>
      )}
      {changes && (
        <p>
          <a href={`/compare?${new URLSearchParams(changes)}`}>
            See every change between these two filings
          </a>
        </p>
      )}
      {result.nearest_facts.length > 0 && (
        <div className="proof">
          {result.nearest_facts.map((fact) => (
            <Figure key={fact.period} fact={fact} />
          ))}
        </div>
      )}
      {result.closest.length > 0 && (
        <div className="proof">
          <h3>{result.status === "changes" ? "The biggest changes" : "Closest passages"}</h3>
          {result.closest.map((passage) => (
            <Closest key={passage.accession + passage.section + passage.start} passage={passage} />
          ))}
        </div>
      )}
      {result.nearest_filings.length > 0 && (
        <ul>
          {result.nearest_filings.map((filing) => (
            <li key={filing.accession}>{filing.label}</li>
          ))}
        </ul>
      )}
      <p className="small">
        {result.scope && `Looked in: ${result.scope}. `}
        {result.search_mode === "keyword" && "Keyword search only, so other wordings may be missed. "}
        {result.model
          ? `Written by ${result.model.replace(/\b(openrouter|groq):/g, "").replaceAll(":free", "")}, with every quote and number checked by code. `
          : result.claims.length > 0 && "Taken straight from reported figures, with no AI model. "}
        Not investment advice.
      </p>
    </section>
  );
}

function Closest({ passage }: { passage: Passage }) {
  const long = passage.text.length > 420;
  return (
    <figure className="sheet">
      <blockquote>{long ? `${passage.text.slice(0, 420).trimEnd()}…` : passage.text}</blockquote>
      <figcaption>
        <span>
          {passage.company} {passage.form}, period ended {day(passage.period_end)},{" "}
          {passage.section_title}
        </span>
        <a href={evidenceLink(passage)}>Read this passage</a>
        <a href={edgar(passage.source_url)}>Open the filing on EDGAR</a>
      </figcaption>
    </figure>
  );
}
