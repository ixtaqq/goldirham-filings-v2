import type { Metadata } from "next";
import { read } from "@/lib/api";
import { day } from "@/lib/format";
import type { Accuracy } from "@/lib/types";

export const metadata: Metadata = { title: "How accurate it is" };
export const dynamic = "force-dynamic";

export default async function AccuracyPage() {
  const { data, error } = await read<Accuracy>("/api/accuracy", 300);
  return (
    <>
      <div>
        <h1>How often it gets things right</h1>
        {data && <p className="lead">{data.summary}</p>}
      </div>
      {!data && <p className="notice problem">{error}</p>}
      {data && (
        <>
          <section>
            <h2>Targets for release</h2>
            <div className="wide" tabIndex={0} role="region" aria-label="Targets and results">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Measure</th>
                    <th scope="col">Target</th>
                    <th scope="col">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <tr key={row.measure}>
                      <th scope="row">{row.measure}</th>
                      <td>{row.target}</td>
                      <td>
                        {row.result ?? "Not measured yet"}
                        {row.note && <div className="small">{row.note}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section>
            <h2>Finding the right passage</h2>
            <p>
              Measured on questions used during development, so expect lower numbers on new ones.
            </p>
            <div className="wide" tabIndex={0} role="region" aria-label="Search results">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Search</th>
                    <th scope="col" className="num">Questions</th>
                    <th scope="col" className="num">Found in the top 10</th>
                    <th scope="col" className="num">Mean reciprocal rank</th>
                  </tr>
                </thead>
                <tbody>
                  {data.retrieval.map((row) => (
                    <tr key={row.search}>
                      <th scope="row">{row.search}</th>
                      <td className="num">{row.questions}</td>
                      <td className="num">{(row.recall_at_10 * 100).toFixed(0)}%</td>
                      <td className="num">{row.mrr.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section>
            <h2>What the checks can&apos;t tell you</h2>
            <ul>
              {data.limits.map((limit) => (
                <li key={limit}>{limit}</li>
              ))}
            </ul>
            <p className="small">Updated {day(data.updated)}.</p>
          </section>
        </>
      )}
    </>
  );
}
