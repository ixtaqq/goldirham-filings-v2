// The API's replies. Kept next to the Pydantic models in filings/ that produce them.

export type FactView = {
  ticker: string;
  company: string;
  part: string;
  name: string;
  concept: string;
  value: string;
  display: string;
  unit: string;
  period: string;
  length: string;
  period_end: string;
  form: string;
  accession: string;
  filed: string;
  source_url: string;
  calculated: string;
};

export type QuoteView = {
  text: string;
  label: string;
  accession: string;
  section: string;
  section_title: string;
  start: number;
  end: number;
  source_url: string;
};

export type ClaimView = {
  text: string;
  quotes: QuoteView[];
  facts: FactView[];
  computed: boolean;
};

export type Passage = {
  ticker: string;
  company: string;
  form: string;
  accession: string;
  period_end: string;
  section: string;
  section_title: string;
  start: number;
  end: number;
  text: string;
  source_url: string;
  table_headings: string[];
};

export type FilingInfo = {
  accession: string;
  ticker: string;
  company: string;
  form: string;
  period_end: string;
  filed_at: string;
  label: string;
};

export type AnswerResult = {
  status: "answered" | "partial" | "declined" | "needs_company" | "changes" | "quota" | "unavailable";
  question: string;
  message: string;
  claims: ClaimView[];
  not_found: string[];
  removed: number;
  scope: string;
  note: string;
  closest: Passage[];
  nearest_filings: FilingInfo[];
  nearest_facts: FactView[];
  comparison: { old: string; new: string; section: string } | null; // and counts
  search_mode: "hybrid" | "keyword" | null;
  model: string | null;
  resets_at: string | null;
};

export type Evidence = { passage: Passage; quote_start: number; quote_end: number };

export type Status = {
  connected: boolean;
  can_connect: boolean;
  live_answers: boolean;
  resets_at: string;
};

export type Coverage = {
  companies: {
    ticker: string;
    name: string;
    filings: FilingInfo[];
    newest_period: string | null;
    passages: number;
    embedded: number;
    figures: number;
  }[];
  filings: number;
  passages: number;
  last_indexed: string | null;
  gaps: string[];
};

export type Piece = { op: "same" | "old" | "new"; text: string };

export type Change = {
  kind: "edited" | "added" | "removed";
  heading: string;
  old_text: string | null;
  old_start: number | null;
  old_end: number | null;
  new_text: string | null;
  new_start: number | null;
  new_end: number | null;
  pieces: Piece[];
};

export type FilingComparison = {
  section_title: string;
  old: FilingInfo;
  new: FilingInfo;
  old_section: string;
  new_section: string;
  result: {
    changes: Change[];
    unchanged: number;
    edited: number;
    added: number;
    removed: number;
    moved: number;
    update_only: boolean;
  };
};

export type Accuracy = {
  updated: string;
  summary: string;
  rows: { measure: string; target: string; result: string | null; note: string }[];
  retrieval: {
    wording: string;
    search: string;
    questions: number;
    recall_at_10: number;
    mrr: number;
  }[];
  limits: string[];
};
