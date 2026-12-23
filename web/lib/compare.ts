import type { Change, FilingInfo } from "./types";

export const KINDS: Record<Change["kind"], string> = {
  edited: "Reworded",
  added: "New",
  removed: "Gone",
};

/** Two annual reports say the most about a year. Without them, the newest two filings. */
export function defaultPair(filings: FilingInfo[]) {
  const annual = filings.filter((filing) => filing.form === "10-K");
  const [later, earlier] = annual.length > 1 ? annual : filings;
  return { old: earlier?.accession ?? "", new: later?.accession ?? "" };
}
