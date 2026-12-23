"use client";

import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import type { AnswerResult, Status } from "@/lib/types";
import { Answer } from "./Answer";

const STAGES = [
  ["finding", "Finding the right filings"],
  ["reading", "Reading passages"],
  ["checking", "Checking every quote and number"],
] as const;

export function Ask({ examples }: { examples: AnswerResult[] }) {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AnswerResult | null>(examples[0] ?? null);
  const [stage, setStage] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [status, setStatus] = useState<Status | null>(null);
  const [account, setAccount] = useState("");
  const asked = useRef(false);
  const running = useRef<AbortController | null>(null);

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
  }, []);

  useEffect(() => {
    if (asked.current && result) document.getElementById("question")?.focus();
  }, [result]);

  async function ask(text: string) {
    running.current?.abort();
    const control = new AbortController();
    running.current = control;
    asked.current = true;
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
        if (event === "stage") setStage(data as string);
        if (event === "problem") throw new Error(data as string);
        if (event === "answer") {
          finished = true;
          setResult(data as AnswerResult);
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

  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim().length > 2) ask(question.trim());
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

  async function disconnect() {
    await fetch("/api/disconnect", { method: "POST" });
    setStatus((now) => now && { ...now, connected: false });
    setAccount("");
  }

  const canConnect = Boolean(status?.can_connect && !status.connected);
  return (
    <>
      <div className="start">
      <form className="ask" onSubmit={submit}>
        <label htmlFor="q">Your question</label>
        <div className="ask-row">
          <textarea
            id="q"
            rows={1}
            maxLength={500}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={sendOnEnter}
            placeholder="What changed in Microsoft's risk factors since last year?"
            aria-describedby="hint"
          />
          <button className="go" disabled={question.trim().length < 3 || stage !== null}>
            Ask
          </button>
        </div>
        <p id="hint" className="small">
          Name the company, and the period if it matters. Your question goes to a free AI service
          that may keep it, so leave out personal details.
        </p>
        {status?.connected && (
          <p className="small">
            Using your own OpenRouter account.{" "}
            <button type="button" className="link" onClick={disconnect}>
              Disconnect it
            </button>
          </p>
        )}
        {account === "failed" && (
          <p className="notice problem" role="alert">
            Your OpenRouter account didn&apos;t connect. Nothing was saved, so you can try again.
          </p>
        )}
      </form>
        {examples.length > 0 && (
          <div>
            <h2>Answers you can open now</h2>
            <ul className="examples">
              {examples.map((example) => (
                <li key={example.question}>
                  <button
                    type="button"
                    className="link"
                    aria-current={result === example}
                    onClick={() => show(example)}
                  >
                    {example.question}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <div role="status">
        {stage && (
          <ol className="steps">
            {STAGES.map(([name, label]) => (
              <li key={name} aria-current={stage === name ? "step" : undefined}>
                {label}
              </li>
            ))}
          </ol>
        )}
      </div>
      {problem && (
        <div className="notice problem" role="alert">
          <strong>No answer this time</strong>
          <p>{problem}</p>
        </div>
      )}
      {result && <Answer key={result.question} result={result} canConnect={canConnect} />}
    </>
  );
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
