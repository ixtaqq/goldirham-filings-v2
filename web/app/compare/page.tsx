import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { Changes } from "@/components/Changes";
import { ComparePicker } from "@/components/ComparePicker";
import { Cover } from "@/components/Cover";
import { Problem } from "@/components/Problem";
import { Lines } from "@/components/Waiting";
import { read } from "@/lib/api";
import { defaultPair, KINDS } from "@/lib/compare";
import { count, day } from "@/lib/format";
import type { Change, Coverage, FilingComparison } from "@/lib/types";

export const metadata: Metadata = { title: "Compare two filings" };

const SHOWN = 15;
type Query = Promise<Record<string, string | string[] | undefined>>;

export default async function ComparePage({ searchParams }: { searchParams: Query }) {
  const given = await searchParams;
  const text = (name: string) => (typeof given[name] === "string" ? given[name] : "");
  const coverage = await read<Coverage>("/api/coverage", 300);
  const cover = (picker?: React.ReactNode) => (
    <Cover
      title="See what a company changed"
      lead="Pick two filings. Changes in dates alone are ignored, and the biggest rewrites come first."
    >
      {picker}
    </Cover>
  );
  if (!coverage.data) {
    return (
      <>
        {cover()}
        <Problem message={coverage.error} again="/compare" />
      </>
    );
  }

  const companies = coverage.data.companies.filter((company) => company.filings.length > 1);
  const company =
    companies.find((c) => c.filings.some((f) => f.accession === text("new"))) ??
    companies.find((c) => c.filings.filter((f) => f.form === "10-K").length > 1) ??
    companies[0];
  if (!company) {
    return (
      <>
        {cover()}
        <Problem title="Nothing to compare yet" message="No company has two filings yet." />
      </>
    );
  }

  const usual = defaultPair(company.filings);
  const chosen = {
    ticker: company.ticker,
    old: text("old") || usual.old,
    new: text("new") || usual.new,
    section: text("section") || "risk factors",
  };
  const query = new URLSearchParams({ old: chosen.old, new: chosen.new, section: chosen.section });
  const kind = text("kind") in KINDS ? (text("kind") as Change["kind"]) : null;
  const key = Object.values(chosen).join();
  return (
    <>
      {cover(<ComparePicker key={key} coverage={coverage.data} chosen={chosen} />)}
      <Suspense key={key} fallback={<Lines label="Reading both filings" />}>
        <Result query={query.toString()} all={text("all") === "1"} kind={kind} />
      </Suspense>
    </>
  );
}

type ResultProps = { query: string; all: boolean; kind: Change["kind"] | null };

async function Result({ query, all, kind }: ResultProps) {
  const base = `/compare?${query}`;
  const { data: found, error, down } = await read<FilingComparison>(`/api${base}`, 300, false);
  if (!found) {
    return (
      <Problem
        title={down ? "The comparison didn't load" : "These can't be compared"}
        message={error}
        again={down ? base : undefined}
      />
    );
  }
  const { result } = found;
  const wanted = kind ? result.changes.filter((change) => change.kind === kind) : result.changes;
  const shown = all ? wanted : wanted.slice(0, SHOWN);
  const filter = kind ? `&kind=${kind}` : "";
  const parts = (["edited", "added", "removed"] as const).map((name) => ({
    name,
    size: result[name],
  }));
  return (
    <section className="wrap desk result">
      <div className="stack">
        <h2>
          {found.new.company}: {found.section_title.toLowerCase()}, {day(found.old.period_end)} to{" "}
          {day(found.new.period_end)}
        </h2>
        <p>
          {count(result.edited, "paragraph")} reworded, {result.added} new and {result.removed}{" "}
          gone. {count(result.unchanged, "paragraph")} stayed the same
          {result.moved > 0 && `, of which ${result.moved} moved`}.
        </p>
        <div className="tally" aria-hidden="true">
          {[...parts, { name: "same", size: result.unchanged }].map(
            ({ name, size }) =>
              size > 0 && <i key={name} className={name} style={{ flexGrow: size }} />,
          )}
        </div>
        {result.update_only && (
          <p className="notice">
            The later filing only updates this section, so text missing from it hasn&apos;t
            necessarily been withdrawn. It isn&apos;t counted as gone.
          </p>
        )}
      </div>
      {result.changes.length === 0 ? (
        <div className="state">
          <strong>Nothing changed</strong>
          <p>Nothing changed apart from dates.</p>
        </div>
      ) : (
        <div className="review">
          <nav className="filter" aria-label="Kinds of change">
            <Link href={base} scroll={false} aria-current={kind === null ? "true" : undefined}>
              All <span>{result.changes.length}</span>
            </Link>
            {parts.map(
              ({ name, size }) =>
                size > 0 && (
                  <Link
                    key={name}
                    href={`${base}&kind=${name}`}
                    scroll={false}
                    className={name}
                    aria-current={kind === name ? "true" : undefined}
                  >
                    {KINDS[name]} <span>{size}</span>
                  </Link>
                ),
            )}
          </nav>
          <Changes
            changes={shown}
            found={{
              old: found.old,
              new: found.new,
              old_section: found.old_section,
              new_section: found.new_section,
            }}
          />
          {shown.length < wanted.length && (
            <p>
              <Link className="quiet" href={`${base}${filter}&all=1`} scroll={false}>
                Show all {wanted.length} changes
              </Link>
            </p>
          )}
        </div>
      )}
    </section>
  );
}
