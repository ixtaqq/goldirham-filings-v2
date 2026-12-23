import type { Metadata } from "next";
import { read } from "@/lib/api";
import { day, edgar } from "@/lib/format";
import type { Evidence } from "@/lib/types";

export const metadata: Metadata = { title: "Filing text" };

type Query = Promise<Record<string, string | string[] | undefined>>;

export default async function EvidencePage({ searchParams }: { searchParams: Query }) {
  const given = await searchParams;
  const query = new URLSearchParams();
  for (const name of ["accession", "section", "start", "end"]) {
    const value = given[name];
    if (typeof value === "string") query.set(name, value);
  }
  const { data } = query.size === 4 ? await read<Evidence>(`/api/evidence?${query}`) : { data: null };
  if (!data) {
    return (
      <>
        <h1>That passage isn&apos;t here</h1>
        <p>
          The link may be old, because offsets change when a filing is read again.{" "}
          <a href="/">Ask the question again</a> for a fresh link.
        </p>
      </>
    );
  }
  const { passage, quote_start: from, quote_end: to } = data;
  return (
    <>
      <div>
        <h1>{passage.section_title}</h1>
        <p className="lead">
          {passage.company} {passage.form} for the period ended {day(passage.period_end)}
        </p>
      </div>
      <figure className="sheet">
        <div className="text">
          <span className="near">{passage.text.slice(0, from)}</span>
          <mark>{passage.text.slice(from, to)}</mark>
          <span className="near">{passage.text.slice(to)}</span>
        </div>
        <figcaption>
          <a href={edgar(passage.source_url)}>Open the filing on EDGAR</a>
          <span>Filing number {passage.accession}</span>
        </figcaption>
      </figure>
    </>
  );
}
