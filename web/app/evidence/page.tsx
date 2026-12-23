import type { Metadata } from "next";
import Link from "next/link";
import { ViewTransition } from "react";
import { Cover } from "@/components/Cover";
import { FilingText } from "@/components/FilingText";
import { Edgar } from "@/components/Proof";
import { Thread } from "@/components/Thread";
import { read } from "@/lib/api";
import { excerpt } from "@/lib/excerpt";
import { day, pageName, plainForm } from "@/lib/format";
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
  const { data, down } =
    query.size === 4
      ? await read<Evidence>(`/api/evidence?${query}`)
      : { data: null, down: false };
  if (!data && down) {
    return (
      <Cover
        title="The filing didn't load"
        lead={
          <>
            The filings service isn&apos;t responding.{" "}
            <a href={`/evidence?${query}#words`}>Try again</a> in a minute.
          </>
        }
      />
    );
  }
  if (!data) {
    return (
      <Cover
        title="That passage isn't here"
        lead={
          <>
            The link may be old, because offsets change when a filing is read again.{" "}
            <Link href="/">Ask the question again</Link> for a fresh link.
          </>
        }
      />
    );
  }
  const { passage, quote_start: from } = data;
  const name = `${passage.company} ${passage.form}`;
  return (
    <>
      <Cover
        title={passage.section_title}
        lead={`${name} for the period ended ${day(passage.period_end)}`}
      />
      <div className="wrap desk evidence">
        <aside className="stack">
          <h2>Where this is from</h2>
          <dl>
            <dt>Company</dt>
            <dd>{passage.company}</dd>
            <dt>Filing</dt>
            <dd>
              {plainForm(passage.form)} ({passage.form})
            </dd>
            <dt>Period ended</dt>
            <dd>{day(passage.period_end)}</dd>
            <dt>Filing number</dt>
            <dd>{passage.accession}</dd>
          </dl>
          <p>
            <Edgar url={passage.source_url} />
          </p>
        </aside>
        <ViewTransition name={pageName({ ...passage, start: passage.start + from })} share="paper" default="none">
          <figure className="sheet drawn full">
            <div className="running">
              <span>
                {name}, period ended {day(passage.period_end)}
              </span>
              <span>{passage.section_title}</span>
            </div>
            <FilingText {...excerpt(data)} id="words" />
            <Thread tied={0} />
          </figure>
        </ViewTransition>
      </div>
    </>
  );
}
