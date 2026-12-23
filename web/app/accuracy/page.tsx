import type { Metadata } from "next";
import { Cover } from "@/components/Cover";
import { Problem } from "@/components/Problem";
import { read } from "@/lib/api";
import { capital, day } from "@/lib/format";
import type { Accuracy } from "@/lib/types";

export const metadata: Metadata = { title: "How accurate it is" };
export const dynamic = "force-dynamic";

export default async function AccuracyPage() {
  const { data, error } = await read<Accuracy>("/api/accuracy", 300);
  return (
    <>
      <Cover title="How often it gets things right" lead={data?.summary} />
      {!data ? <Problem message={error} again="/accuracy" /> : <Scores data={data} />}
    </>
  );
}

function Scores({ data }: { data: Accuracy }) {
  const measured = data.rows.filter((row) => row.result !== null).length;
  const wordings = [...new Set(data.retrieval.map((row) => row.wording))];
  return (
    <div className="wrap desk">
      <section className="stack">
        <h2>Targets for release</h2>
        <p>
          {measured} of {data.rows.length} measured so far. The shaded part of each bar is where the
          result has to land.
        </p>
        <ul className="targets">
          {data.rows.map((row) => (
            <li key={row.measure}>
              <div>
                <h3>{row.measure}</h3>
                {row.note && <p className="small">{row.note}</p>}
              </div>
              <Track target={row.target} result={row.result} />
              <dl>
                <div>
                  <dt>Target</dt>
                  <dd>{capital(row.target)}</dd>
                </div>
                <div>
                  <dt>Result</dt>
                  <dd className={row.result === null ? "unknown" : undefined}>
                    {row.result ?? "Not measured yet"}
                  </dd>
                </div>
              </dl>
            </li>
          ))}
        </ul>
      </section>
      <section className="stack">
        <h2>Finding the right passage</h2>
        <p>
          Measured on 96 filings. The same questions are asked twice, in two wordings. They were used
          during development, so expect lower numbers on new ones.
        </p>
        {wordings.map((wording) => (
          <div key={wording} className="wording">
            <h3>{wording}</h3>
            <div className="finds">
              {data.retrieval
                .filter((row) => row.wording === wording)
                .map((row) => (
                  <div key={row.search}>
                    <h4>{row.search}</h4>
                    <dl>
                      <Score
                        name="Found in the top 10"
                        value={`${(row.recall_at_10 * 100).toFixed(0)}%`}
                        share={row.recall_at_10}
                      />
                      <Score name="Mean reciprocal rank" value={row.mrr.toFixed(2)} share={row.mrr} />
                    </dl>
                    <p className="small">{row.questions} questions</p>
                  </div>
                ))}
            </div>
          </div>
        ))}
        <p className="small">
          A mean reciprocal rank of 1.00 would mean the right passage always came first.
        </p>
      </section>
      <section className="gap">
        <h2>What the checks can&apos;t tell you</h2>
        <ul className="bullets">
          {data.limits.map((limit) => (
            <li key={limit}>{limit}</li>
          ))}
        </ul>
        <p className="small">Updated {day(data.updated)}.</p>
      </section>
    </div>
  );
}

function Score({ name, value, share }: { name: string; value: string; share: number }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
      <i className="meter" aria-hidden="true">
        <i style={{ width: `${share * 100}%` }} />
      </i>
    </div>
  );
}

/** Zero to a hundred per cent, with the target shaded. A result is only drawn if there is one.
 *  The same facts are in words beside it. */
function Track({ target, result }: { target: string; result: string | null }) {
  const goal = /(at least|at most) (\d+(?:\.\d+)?)%/.exec(target);
  const reached = result && /(\d+(?:\.\d+)?)%/.exec(result);
  if (!goal) return <div className="track empty" aria-hidden="true" />;
  const line = Number(goal[2]);
  const zone = goal[1] === "at least" ? { left: `${line}%`, right: 0 } : { left: 0, right: `${100 - line}%` };
  return (
    <div className="track" aria-hidden="true">
      <i className="zone" style={zone} />
      {reached && <i className="pin" style={{ left: `${reached[1]}%` }} />}
    </div>
  );
}
