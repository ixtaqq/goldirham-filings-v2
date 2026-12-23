"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState, useTransition } from "react";
import type { Coverage } from "@/lib/types";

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
    const { old, new: later, section } = pick;
    start(() => router.push(`/compare?${new URLSearchParams({ old, new: later, section })}`));
  }

  const options = filings.map((filing) => (
    <option key={filing.accession} value={filing.accession}>
      {filing.form}, {filing.period_end}
    </option>
  ));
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
          {options}
        </select>
      </label>
      <label>
        Later filing
        <select value={pick.new} onChange={(event) => setPick({ ...pick, new: event.target.value })}>
          {options}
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
      <button className="go" disabled={busy || pick.old === pick.new}>
        {busy ? "Comparing" : "Compare"}
      </button>
    </form>
  );
}

/** Two annual reports say the most about a year. Without them, the newest two filings. */
export function defaultPair(filings: Coverage["companies"][number]["filings"]) {
  const annual = filings.filter((filing) => filing.form === "10-K");
  const [later, earlier] = annual.length > 1 ? annual : filings;
  return { old: earlier?.accession ?? "", new: later?.accession ?? "" };
}
