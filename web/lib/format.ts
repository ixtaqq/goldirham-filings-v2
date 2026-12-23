import type { Passage } from "./types";

/** "July 26, 2026". Filing dates have no time zone, so none is applied. */
export function day(iso: string, month: "long" | "short" = "long"): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-US", {
    timeZone: "UTC",
    year: "numeric",
    month,
    day: "numeric",
  });
}

type Place = { accession: string; section: string; start: number; end: number };

export function evidenceQuery(place: Place) {
  return new URLSearchParams({
    accession: place.accession,
    section: place.section,
    start: String(place.start),
    end: String(place.end),
  }).toString();
}

/** The page that shows these words in the filing, opened at the words themselves. */
export function evidenceLink(place: Place) {
  return `/evidence?${evidenceQuery(place)}#words`;
}

/** Where a reader can open the filing itself. */
export function edgar(url: string): string {
  return url.startsWith("https://www.sec.gov/") ? url : "https://www.sec.gov/edgar/search/";
}

/** "10-K" means nothing to a first-time reader, so the plain name goes with it. */
export function plainForm(form: string): string {
  return form === "10-K" ? "Annual report" : form === "10-Q" ? "Quarterly report" : form;
}

export function passageLabel(passage: Passage): string {
  return `${passage.company} ${passage.form}, period ended ${day(passage.period_end)}`;
}

export function count(n: number, noun: string): string {
  return `${n.toLocaleString("en-US")} ${noun}${n === 1 ? "" : "s"}`;
}

export function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The same words on two pages of this site are one sheet of paper, so it can move between them. */
export function pageName(place: Pick<Place, "accession" | "section" | "start">): string {
  return `page-${place.accession}-${place.section}-${place.start}`.replace(/[^\w-]/g, "_");
}
