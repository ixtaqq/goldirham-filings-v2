import type { Metadata } from "next";
import { read } from "@/lib/api";
import { day } from "@/lib/format";
import type { Coverage } from "@/lib/types";

export const metadata: Metadata = { title: "What is covered" };
export const dynamic = "force-dynamic";

export default async function CoveragePage() {
  const { data, error } = await read<Coverage>("/api/coverage", 300);
  return (
    <>
      <div>
        <h1>What you can ask about</h1>
        <p className="lead">
          Annual reports (10-K) and quarterly reports (10-Q) from 12 chip and cloud companies.
          Earnings calls, press releases and share prices aren&apos;t included.
        </p>
      </div>
      {!data && <p className="notice problem">{error}</p>}
      {data && (
        <>
          <p>
            {data.filings} filings are indexed
            {data.last_indexed && `, last updated ${day(data.last_indexed)}`}.
          </p>
          <div className="wide" tabIndex={0} role="region" aria-label="Filings for each company">
            <table>
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  <th scope="col">Annual reports</th>
                  <th scope="col">Quarterly reports</th>
                  <th scope="col">Newest period</th>
                </tr>
              </thead>
              <tbody>
                {data.companies.map((company) => (
                  <tr key={company.ticker}>
                    <th scope="row">{company.name}</th>
                    <td>{dates(company.filings, "10-K")}</td>
                    <td>{dates(company.filings, "10-Q")}</td>
                    <td>{company.newest_period ? day(company.newest_period) : "Not indexed yet"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.gaps.length > 0 && (
            <section>
              <h2>Known gaps</h2>
              <ul>
                {data.gaps.map((gap) => (
                  <li key={gap}>{gap}</li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </>
  );
}

function dates(filings: Coverage["companies"][number]["filings"], form: string) {
  const held = filings.filter((filing) => filing.form === form);
  return held.map((filing) => <div key={filing.accession}>{day(filing.period_end)}</div>);
}
