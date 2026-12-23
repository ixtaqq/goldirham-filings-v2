/** "July 26, 2026". Filing dates have no time zone, so none is applied. */
export function day(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-US", {
    timeZone: "UTC",
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

export function evidenceLink(q: { accession: string; section: string; start: number; end: number }) {
  const query = new URLSearchParams({
    accession: q.accession,
    section: q.section,
    start: String(q.start),
    end: String(q.end),
  });
  return `/evidence?${query}`;
}

/** Where a reader can open the filing itself. */
export function edgar(url: string): string {
  return url.startsWith("https://www.sec.gov/") ? url : "https://www.sec.gov/edgar/search/";
}
