import type { Metadata } from "next";
import Link from "next/link";
import { Cover } from "@/components/Cover";
import { Icon } from "@/components/Icon";
import { Problem } from "@/components/Problem";
import { read } from "@/lib/api";
import { count, day } from "@/lib/format";
import type { Coverage, FilingInfo } from "@/lib/types";

export const metadata: Metadata = { title: "What is covered" };
export const dynamic = "force-dynamic";

type Company = Coverage["companies"][number];

export default async function CoveragePage() {
  const { data, error } = await read<Coverage>("/api/coverage", 300);
  return (
    <>
      <Cover
        title="What you can ask about"
        lead="Annual reports (10-K) and quarterly reports (10-Q) from 12 chip and cloud companies. Earnings calls, press releases and share prices aren't included."
      />
      {!data ? <Problem message={error} again="/coverage" /> : <Shelf data={data} />}
    </>
  );
}

function Shelf({ data }: { data: Coverage }) {
  const scale = timeline(data.companies.flatMap((company) => company.filings));
  return (
    <div className="wrap desk">
      <section className="stack">
        <h2>
          {data.filings} filings are indexed
          {data.last_indexed && `, last updated ${day(data.last_indexed)}`}
        </h2>
        <dl className="forms">
          <div>
            <dt>
              <i className="doc annual" aria-hidden="true" />
              10-K
            </dt>
            <dd>The annual report. It covers a whole year, including the fourth quarter.</dd>
          </div>
          <div>
            <dt>
              <i className="doc" aria-hidden="true" />
              10-Q
            </dt>
            <dd>The quarterly report. Companies file one for each of the first three quarters.</dd>
          </div>
        </dl>
        <div className="shelf">
          {scale && (
            <div className="scale" aria-hidden="true">
              {scale.years.map(({ year, at }) => (
                <span key={year} style={{ left: `${at}%` }} data-end={at > 88 || undefined}>
                  {year}
                </span>
              ))}
            </div>
          )}
          <ul>
            {data.companies.map((company) => (
              <li key={company.ticker}>
                {company.filings.length === 0 ? (
                  <div className="company none">
                    <span className="who">{company.name}</span>
                    <span className="small">Not indexed yet</span>
                  </div>
                ) : (
                  <Held company={company} gaps={data.gaps} at={scale!.at} years={scale!.years} />
                )}
              </li>
            ))}
          </ul>
        </div>
      </section>
      {data.gaps.length > 0 && (
        <section className="stack">
          <h2>Known gaps</h2>
          <ul className="bullets gaps">
            {data.gaps.map((gap) => (
              <li key={gap}>{gap}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

type Scale = NonNullable<ReturnType<typeof timeline>>;

function Held({ company, gaps, at, years }: { company: Company; gaps: string[] } & Pick<Scale, "at" | "years">) {
  const annual = company.filings.filter((filing) => filing.form === "10-K");
  const quarterly = company.filings.filter((filing) => filing.form !== "10-K");
  const whole = (filing: FilingInfo) => gaps.some((gap) => gap.includes(filing.label));
  const [later, earlier] = annual.filter((filing) => !whole(filing));
  return (
    <details className="company">
      <summary>
        <span className="who">{company.name}</span>
        <span className="small">
          {count(company.filings.length, "filing")}
          {company.newest_period && `, newest to ${day(company.newest_period, "short")}`}
        </span>
        <span className="line" aria-hidden="true">
          {years.map(({ year, at: left }) => (
            <b key={year} style={{ left: `${left}%` }} />
          ))}
          {company.filings.map((filing) => (
            <i
              key={filing.accession}
              className={filing.form === "10-K" ? "doc annual" : "doc"}
              style={{ left: `${at(filing)}%`, "--n": Math.round(at(filing) / 12) } as React.CSSProperties}
            />
          ))}
        </span>
        <Icon name="chevron" />
      </summary>
      <div className="held">
        <Dates name="Annual reports (10-K)" filings={annual} whole={whole} />
        <Dates name="Quarterly reports (10-Q)" filings={quarterly} whole={whole} />
        {earlier && later && (
          <p>
            <Link href={`/compare?${new URLSearchParams({ old: earlier.accession, new: later.accession, section: "risk factors" })}`}>
              See what changed in {company.name}&apos;s risk factors
            </Link>
          </p>
        )}
      </div>
    </details>
  );
}

function Dates({
  name,
  filings,
  whole,
}: {
  name: string;
  filings: FilingInfo[];
  whole: (filing: FilingInfo) => boolean;
}) {
  return (
    <div>
      <h3>{name}</h3>
      {filings.length === 0 && <p className="small">None yet</p>}
      <ul>
        {filings.map((filing) => (
          <li key={filing.accession}>
            {day(filing.period_end)}
            {whole(filing) && <span className="small">, held as one section</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Where each period falls between the oldest and newest filing held, as a percentage. */
function timeline(filings: FilingInfo[]) {
  if (filings.length === 0) return null;
  const month = 30.4 * 86_400_000;
  const times = filings.map((filing) => Date.parse(filing.period_end));
  const first = Math.min(...times) - month;
  const last = Math.max(...times) + month;
  const place = (time: number) => ((time - first) / (last - first)) * 100;
  const years = [];
  for (let year = new Date(first).getUTCFullYear() + 1; Date.UTC(year, 0) < last; year++) {
    years.push({ year, at: place(Date.UTC(year, 0)) });
  }
  return { years, at: (filing: FilingInfo) => place(Date.parse(filing.period_end)) };
}
