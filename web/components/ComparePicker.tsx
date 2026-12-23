"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState, useTransition } from "react";
import { defaultPair } from "@/lib/compare";
import { day } from "@/lib/format";
import type { Coverage, FilingInfo } from "@/lib/types";

export const SECTIONS = [
  ["risk factors", "Risk factors"],
  ["management discussion", "Management's discussion"],
  ["legal proceedings", "Legal proceedings"],
  ["market risk", "Market risk"],
  ["controls", "Controls and procedures"],
] as const;

type Chosen = { ticker: string; old: string; new: string; section: string };

export function ComparePicker({ coverage, chosen }: { coverage: Coverage; chosen: Chosen }) {
  const router = useRouter();
  const [pick, setPick] = useState(chosen);
  const [busy, start] = useTransition();
  const companies = coverage.companies.filter((company) => company.filings.length > 1);
  const filings = companies.find((company) => company.ticker === pick.ticker)?.filings ?? [];

  function changeCompany(ticker: string) {
    const held = companies.find((company) => company.ticker === ticker)?.filings ?? [];
    setPick({ ...pick, ticker, ...defaultPair(held) });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const ends = (id: string) => filings.find((filing) => filing.accession === id)?.period_end ?? "";
    // Picked the wrong way round, they are still the two filings the reader meant.
    const [old, later] = ends(pick.old) > ends(pick.new) ? [pick.new, pick.old] : [pick.old, pick.new];
    const query = new URLSearchParams({ old, new: later, section: pick.section });
    start(() => router.push(`/compare?${query}`));
  }

  return (
    <form className="picker" onSubmit={submit}>
      <label>
        Company
        <select value={pick.ticker} onChange={(event) => changeCompany(event.target.value)}>
          {companies.map((company) => (
            <option key={company.ticker} value={company.ticker}>
              {company.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Earlier filing
        <select value={pick.old} onChange={(event) => setPick({ ...pick, old: event.target.value })}>
          <Filings filings={filings} />
        </select>
      </label>
      <label>
        Later filing
        <select value={pick.new} onChange={(event) => setPick({ ...pick, new: event.target.value })}>
          <Filings filings={filings} />
        </select>
      </label>
      <label>
        Section
        <select
          value={pick.section}
          onChange={(event) => setPick({ ...pick, section: event.target.value })}
        >
          {SECTIONS.map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <button className="go light" disabled={busy || pick.old === pick.new}>
        {busy ? "Comparing" : "Compare"}
      </button>
      {pick.old === pick.new && <p className="small">Choose two different filings.</p>}
    </form>
  );
}

function Filings({ filings }: { filings: FilingInfo[] }) {
  const groups = [
    ["Annual reports", filings.filter((filing) => filing.form === "10-K")],
    ["Quarterly reports", filings.filter((filing) => filing.form !== "10-K")],
  ] as const;
  return groups.map(
    ([name, held]) =>
      held.length > 0 && (
        <optgroup key={name} label={name}>
          {held.map((filing) => (
            <option key={filing.accession} value={filing.accession}>
              {filing.form}, {day(filing.period_end, "short")}
            </option>
          ))}
        </optgroup>
      ),
  );
}
