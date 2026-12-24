"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { AnswerResult, Status } from "@/lib/types";
import { Answer, clock } from "./Answer";
import { Icon } from "./Icon";
import { Words } from "./Words";
import { type Stage, Working } from "./Working";

export type Company = { name: string; comparable: boolean };

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;
const LAST = "filings:last-answer";

export function Ask({ examples, companies }: { examples: AnswerResult[]; companies: Company[] }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState("");
  const [result, setResult] = useState<AnswerResult | null>(examples[0] ?? null);
  const [stage, setStage] = useState<Stage | null>(null);
  const [problem, setProblem] = useState("");
  const [status, setStatus] = useState<Status | null>(null);
  const [account, setAccount] = useState("");
  const [short, setShort] = useState(false);
  const [ready, setReady] = useState(false);
  const asked = useRef(false);
  const running = useRef<AbortController | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);

  // A live answer is scarce, so reading a passage on another page must not lose it. It is kept
  // in this tab only, and goes when the tab closes.
  useBeforePaint(() => {
    // On a slow connection people type before this code has arrived. Keep what they typed.
    if (field.current?.value) setQuestion(field.current.value);
    setReady(true);
    const last = remembered();
    if (last) setResult(last);
  }, []);

  useEffect(() => {
    fetch("/api/status")
      .then((reply) => (reply.ok ? reply.json() : null))
      .then(setStatus)
      .catch(() => {});
    const outcome = new URLSearchParams(location.search).get("account");
    if (outcome) {
      setAccount(outcome);
      history.replaceState(null, "", "/");
    }
    return () => running.current?.abort();
  }, []);

  useEffect(() => {
    if (!asked.current) return;
    if (stage === "finding") {
      field.current?.blur(); // puts a phone's keyboard away
      bringUp(document.getElementById("working"));
    }
    if (result) {
      const heading = document.getElementById("question");
      heading?.focus({ preventScroll: true });
      bringUp(heading?.closest("section"));
    }
  }, [result, stage]);

  async function ask(text: string) {
    running.current?.abort();
    const control = new AbortController();
    running.current = control;
    asked.current = true;
    setQuestion(text);
    setAsking(text);
    setProblem("");
    setResult(null);
    setStage("finding");
    try {
      const reply = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text }),
        signal: control.signal,
      });
      if (!reply.ok || !reply.body) {
        const body = await reply.json().catch(() => ({}));
        throw new Error(body.error ?? "That question didn't go through. Try again.");
      }
      let finished = false;
      for await (const { event, data } of readEvents(reply.body)) {
        if (event === "stage") setStage(data as Stage);
        if (event === "problem") throw new Error(data as string);
        if (event === "answer") {
          finished = true;
          setResult(data as AnswerResult);
          remember(data as AnswerResult);
        }
      }
      if (!finished) throw new Error("The answer stopped partway. Ask again.");
    } catch (error) {
      if (control.signal.aborted) return;
      setProblem(
        error instanceof Error && !(error instanceof TypeError)
          ? error.message
          : "The connection dropped. Check it and ask again.",
      );
    }
    setStage(null);
  }

  function stop() {
    running.current?.abort();
    asked.current = false;
    setStage(null);
    setResult(remembered() ?? examples[0] ?? null);
    field.current?.focus();
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim().length > 2) return void ask(question.trim());
    setShort(true);
    field.current?.focus();
  }

  function sendOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) submit(event);
  }

  function show(example: AnswerResult) {
    running.current?.abort();
    asked.current = true;
    setStage(null);
    setProblem("");
    setResult(example);
  }

  function fill(text: string) {
    setQuestion(text);
    field.current?.focus();
  }

  async function disconnect() {
    await fetch("/api/disconnect", { method: "POST" });
    setStatus((now) => now && { ...now, connected: false });
    setAccount("");
  }

  const canConnect = Boolean(status?.can_connect && !status.connected);
  return (
    <>
      <div className="cover">
        <div className="wrap start">
          <div className="headline">
            <h1>Ask what a company told the SEC</h1>
            <p className="lead">
              Every sentence in the answer opens the exact words in the filing behind it, so you
              can check it yourself.
            </p>
          </div>
          <div>
            <form className="ask" onSubmit={submit}>
              <label htmlFor="q">Your question</label>
              <div className="box">
                <textarea
                  id="q"
                  ref={field}
                  rows={1}
                  maxLength={500}
                  value={question}
                  onChange={(event) => {
                    setQuestion(event.target.value);
                    setShort(false);
                  }}
                  onKeyDown={sendOnEnter}
                  placeholder="What changed in Microsoft's risk factors since last year?"
                  aria-describedby={short ? "short hint" : "hint"}
                  aria-invalid={short || undefined}
                  enterKeyHint="send"
                />
                <button className="go" disabled={!ready || stage !== null}>
                  Ask
                </button>
              </div>
              {short && (
                <p id="short" className="account" role="alert">
                  Type a question first, or open a ready answer.
                </p>
              )}
              <p id="hint" className="small">
                Name the company, and the period if it matters. Your question goes to Cloudflare
                for the search, and through OpenRouter to Particle AI or Prime Intellect for the
                answer. Leave out personal details.{" "}
                <a href="https://github.com/ixtaqq/goldirham-filings-v2/blob/main/docs/providers.md">
                  What each company does with it
                </a>
              </p>
              {status && !status.live_answers && (
                <p className="small">
                  AI answers are paused until {clock(status.resets_at)} your time. Figures,
                  comparisons and saved answers still work.
                </p>
              )}
              {status?.connected && (
                <p className="small">
                  Using your own OpenRouter account.{" "}
                  <button type="button" className="link" onClick={disconnect}>
                    Disconnect it
                  </button>
                </p>
              )}
              {account === "failed" && (
                <p className="account" role="alert">
                  Your OpenRouter account didn&apos;t connect. Nothing was saved, so you can try
                  again.
                </p>
              )}
              {companies.length > 0 && (
                <Help companies={companies} onPick={fill} open={examples.length === 0} />
              )}
            </form>
          </div>
          {examples.length > 0 && (
            <div className="ready">
              <h2>Answers you can open now</h2>
              <ul>
                {examples.map((example) => (
                  <li key={example.question}>
                    <button
                      type="button"
                      className="pick"
                      aria-current={result === example}
                      onClick={() => show(example)}
                    >
                      <span>
                        <Words>{example.question}</Words>
                      </span>
                      <Icon name="right" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
      {(stage || problem || result) && (
        <div className="wrap reading">
          <p className="hush" role="status">
            {stage === "finding" && "Finding the right filings"}
            {stage === "reading" && "Reading passages"}
            {stage === "checking" && "Checking every quote and number"}
          </p>
          {stage && <Working stage={stage} question={asking} onStop={stop} />}
          {problem && (
            <div className="state" role="alert">
              <strong>No answer this time</strong>
              <p>{problem}</p>
              <button type="button" className="quiet" onClick={() => ask(asking)}>
                Try that question again
              </button>
            </div>
          )}
          {result && !stage && (
            <Answer
              key={result.question}
              result={result}
              canConnect={canConnect}
              example={examples.includes(result)}
              companies={companies.map((company) => company.name)}
              onAsk={ask}
            />
          )}
        </div>
      )}
    </>
  );
}

/** Someone who has never read a filing doesn't know what one can answer. */
function Help({
  companies,
  onPick,
  open,
}: {
  companies: Company[];
  onPick: (question: string) => void;
  open: boolean;
}) {
  const [chosen, setChosen] = useState<Company | null>(null);
  const its = chosen && (chosen.name.endsWith("s") ? `${chosen.name}'` : `${chosen.name}'s`);
  return (
    <details className="help" open={open}>
      <summary>
        <Icon name="chevron" />
        Not sure what to ask?
      </summary>
      <div className="stack">
        <p className="small" id="help">
          Pick a company, then a question. You can change it before you ask.
        </p>
        <div className="chips" role="group" aria-labelledby="help">
          {companies.map((company) => (
            <button
              key={company.name}
              type="button"
              className="chip"
              aria-pressed={company === chosen}
              onClick={() => setChosen(company)}
            >
              {company.name}
            </button>
          ))}
        </div>
        {chosen && (
          <ul className="picks">
            {[
              `What was ${its} revenue in its latest 10-Q?`,
              `By how much did ${its} revenue grow in its latest 10-K?`,
              `What was ${its} net income in its latest 10-K?`,
              ...(chosen.comparable ? [`What changed in ${its} risk factors since last year?`] : []),
            ].map((question) => (
              <li key={question}>
                <button type="button" className="pick" onClick={() => onPick(question)}>
                  <span>
                    <Words>{question}</Words>
                  </span>
                  <Icon name="right" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function bringUp(section: Element | null | undefined) {
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  section?.scrollIntoView({ behavior: still ? "instant" : "smooth", block: "start" });
}

function remember(result: AnswerResult) {
  try {
    sessionStorage.setItem(LAST, JSON.stringify(result));
  } catch {
    // Storage can be full or refused. The answer is still on screen.
  }
}

function remembered(): AnswerResult | null {
  try {
    return JSON.parse(sessionStorage.getItem(LAST) ?? "null") as AnswerResult | null;
  } catch {
    return null;
  }
}

/** Server-sent events from a fetch, which EventSource can't do for a POST. */
async function* readEvents(body: ReadableStream<Uint8Array<ArrayBuffer>>) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let held = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    held += value.replaceAll("\r\n", "\n");
    let end = held.indexOf("\n\n");
    while (end >= 0) {
      const lines = held.slice(0, end).split("\n");
      held = held.slice(end + 2);
      end = held.indexOf("\n\n");
      const event = lines.find((line) => line.startsWith("event: "))?.slice(7);
      const data = lines
        .filter((line) => line.startsWith("data: "))
        .map((line) => line.slice(6))
        .join("\n");
      if (event && data) yield { event, data: JSON.parse(data) as unknown };
    }
  }
}
