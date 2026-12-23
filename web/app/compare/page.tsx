import type { Metadata } from "next";
import { ComparePicker } from "@/components/ComparePicker";
import { read } from "@/lib/api";
import { day, evidenceLink } from "@/lib/format";
import type { Change, Coverage, FilingComparison } from "@/lib/types";

export const metadata: Metadata = { title: "Compare two filings" };

const SHOWN = 15;
const KINDS = { edited: "Reworded", added: "New", removed: "Gone" };
type Query = Promise<Record<string, string | string[] | undefined>>;

export default async function ComparePage({ searchParams }: { searchParams: Query }) {
  const given = await searchParams;
  const text = (name: string) => (typeof given[name] === "string" ? given[name] : "");
  const coverage = await read<Coverage>("/api/coverage", 300);
  const intro = (
    <div>
      <h1>See what a company changed</h1>
      <p className="lead">
        Pick two filings. Changes in dates alone are ignored, and the biggest rewrites come first.
      </p>
    </div>
  );
  if (!coverage.data) return <>{intro}<p className="notice problem">{coverage.error}</p></>;

  const companies = coverage.data.companies.filter((company) => company.filings.length > 1);
  const company =
    companies.find((c) => c.filings.some((f) => f.accession === text("new"))) ??
    companies.find((c) => c.filings.filter((f) => f.form === "10-K").length > 1) ??
    companies[0];
  if (!company) return <>{intro}<p className="notice">No company has two filings yet.</p></>;

  const annual = company.filings.filter((f) => f.form === "10-K");
  const [later, earlier] = annual.length > 1 ? annual : company.filings;
  const chosen = {
    ticker: company.ticker,
    old: text("old") || (earlier?.accession ?? ""),
    new: text("new") || (later?.accession ?? ""),
    section: text("section") || "risk factors",
  };
  const query = new URLSearchParams({ old: chosen.old, new: chosen.new, section: chosen.section });
  const found = await read<FilingComparison>(`/api/compare?${query}`);
  const all = text("all") === "1";
  const key = Object.values(chosen).join();
  return (
    <>
      {intro}
      <ComparePicker key={key} coverage={coverage.data} chosen={chosen} />
      {found.data ? (
        <Result found={found.data} all={all} more={`/compare?${query}&all=1`} />
      ) : (
        <p className="notice problem">{found.error}</p>
      )}
    </>
  );
}

function Result({ found, all, more }: { found: FilingComparison; all: boolean; more: string }) {
  const { result } = found;
  const shown = all ? result.changes : result.changes.slice(0, SHOWN);
  return (
    <section>
      <h2>
        {found.new.company}: {found.section_title.toLowerCase()}, {day(found.old.period_end)} to{" "}
        {day(found.new.period_end)}
      </h2>
      <p>
        {count(result.edited, "paragraph")} reworded, {result.added} new and {result.removed} gone.{" "}
        {count(result.unchanged, "paragraph")} stayed the same
        {result.moved > 0 && `, of which ${result.moved} moved`}.
      </p>
      {result.update_only && (
        <p className="notice">
          The later filing only updates this section, so text missing from it hasn&apos;t
          necessarily been withdrawn. It isn&apos;t counted as gone.
        </p>
      )}
      {result.changes.length === 0 && <p>Nothing changed apart from dates.</p>}
      <ol className="changes">
        {shown.map((change) => (
          <li key={`${change.old_start}-${change.new_start}`}>
            <h3>
              {KINDS[change.kind]}
              {change.heading && ` in “${change.heading.slice(0, 90)}”`}
            </h3>
            <Sides change={change} found={found} />
          </li>
        ))}
      </ol>
      {shown.length < result.changes.length && (
        <p>
          <a href={more}>Show all {result.changes.length} changes</a>
        </p>
      )}
    </section>
  );
}

function Sides({ change, found }: { change: Change; found: FilingComparison }) {
  return (
    <div className="sides">
      {change.old_text !== null && (
        <figure className="sheet">
          <blockquote>
            {change.pieces.length === 0 && <del>{change.old_text}</del>}
            {change.pieces.map(
              (piece, n) =>
                piece.op !== "new" &&
                (piece.op === "old" ? <del key={n}>{piece.text}</del> : piece.text),
            )}
          </blockquote>
          <figcaption>
            <span>
              {found.old.form}, {day(found.old.period_end)}
            </span>
            <a href={evidenceLink(place(found.old.accession, found.old_section, change.old_start, change.old_end))}>
              Read in the filing
            </a>
          </figcaption>
        </figure>
      )}
      {change.new_text !== null && (
        <figure className="sheet">
          <blockquote>
            {change.pieces.length === 0 && <ins>{change.new_text}</ins>}
            {change.pieces.map(
              (piece, n) =>
                piece.op !== "old" &&
                (piece.op === "new" ? <ins key={n}>{piece.text}</ins> : piece.text),
            )}
          </blockquote>
          <figcaption>
            <span>
              {found.new.form}, {day(found.new.period_end)}
            </span>
            <a href={evidenceLink(place(found.new.accession, found.new_section, change.new_start, change.new_end))}>
              Read in the filing
            </a>
          </figcaption>
        </figure>
      )}
    </div>
  );
}

function place(accession: string, section: string, start: number | null, end: number | null) {
  return { accession, section, start: start ?? 0, end: end ?? 1 };
}

function count(n: number, noun: string) {
  return `${n} ${noun}${n === 1 ? "" : "s"}`;
}
