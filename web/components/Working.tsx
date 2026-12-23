import { Icon } from "./Icon";
import { Words } from "./Words";

export type Stage = "finding" | "reading" | "checking";

const STAGES: [Stage, string][] = [
  ["finding", "Finding the right filings"],
  ["reading", "Reading passages"],
  ["checking", "Checking every quote and number"],
];

/** The step the server is really on. The page beside it acts out the same step. */
export function Working({ stage, question, onStop }: { stage: Stage; question: string; onStop: () => void }) {
  const now = STAGES.findIndex(([name]) => name === stage);
  return (
    <section className="working" id="working" aria-label="Working on your answer">
      <div className="stack">
        <h2>
          <Words>{question}</Words>
        </h2>
        <ol className="steps">
          {STAGES.map(([name, label], n) => (
            <li
              key={name}
              className={n < now ? "done" : undefined}
              aria-current={n === now ? "step" : undefined}
            >
              <span className="dot">{n < now && <Icon name="check" />}</span>
              {label}
            </li>
          ))}
        </ol>
        <p>
          <button type="button" className="quiet" onClick={onStop}>
            Stop
          </button>
        </p>
      </div>
      <div className="pile" data-stage={stage} aria-hidden="true">
        {[1, 2, 3].map((page) => (
          <div className="page" key={page}>
            {Array.from({ length: 14 }, (_, line) => (
              <i key={line} />
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
