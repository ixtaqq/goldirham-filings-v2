CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE companies (
    cik     bigint PRIMARY KEY,
    ticker  text NOT NULL UNIQUE,
    name    text NOT NULL
);

CREATE TABLE filings (
    accession       text PRIMARY KEY,
    cik             bigint NOT NULL REFERENCES companies (cik),
    form            text NOT NULL CHECK (form IN ('10-K', '10-Q')),
    period_end      date NOT NULL,
    filed_at        date NOT NULL,
    fiscal_year     int,
    fiscal_period   text CHECK (fiscal_period IN ('FY', 'Q1', 'Q2', 'Q3')),
    source_url      text NOT NULL,
    parser_version  text NOT NULL,
    indexed_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX filings_by_company ON filings (cik, period_end DESC);

CREATE TABLE sections (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    accession  text NOT NULL REFERENCES filings (accession) ON DELETE CASCADE,
    ordinal    int NOT NULL,
    item       text NOT NULL,
    title      text NOT NULL,
    text       text NOT NULL,
    UNIQUE (accession, item)
);

CREATE TABLE chunks (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    section_id  bigint NOT NULL REFERENCES sections (id) ON DELETE CASCADE,
    ordinal     int NOT NULL,
    start_char  int NOT NULL,
    end_char    int NOT NULL CHECK (end_char > start_char),
    text        text NOT NULL,
    tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED,
    UNIQUE (section_id, ordinal)
);
CREATE INDEX chunks_words ON chunks USING gin (tsv);

-- Its own table, keyed by model, so two embedding models can coexist during a change.
-- halfvec has no fixed size here: the size belongs to the model, not the schema.
CREATE TABLE embeddings (
    chunk_id  bigint NOT NULL REFERENCES chunks (id) ON DELETE CASCADE,
    model     text NOT NULL,
    vector    halfvec NOT NULL,
    PRIMARY KEY (chunk_id, model)
);

CREATE TABLE query_embeddings (
    model       text NOT NULL,
    query_hash  text NOT NULL,
    vector      halfvec NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (model, query_hash)
);

CREATE TABLE facts (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cik            bigint NOT NULL REFERENCES companies (cik),
    concept        text NOT NULL,
    label          text NOT NULL,
    unit           text NOT NULL,
    period_start   date,
    period_end     date NOT NULL,
    value          numeric NOT NULL,
    accession      text NOT NULL,
    form           text NOT NULL,
    fiscal_year    int,
    fiscal_period  text,
    filed          date NOT NULL
);
CREATE INDEX facts_lookup ON facts (cik, concept, period_end);
CREATE INDEX facts_by_filing ON facts (accession);

CREATE TABLE comparisons (
    old_accession   text NOT NULL REFERENCES filings (accession) ON DELETE CASCADE,
    new_accession   text NOT NULL REFERENCES filings (accession) ON DELETE CASCADE,
    section         text NOT NULL,
    engine_version  text NOT NULL,
    result          jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (old_accession, new_accession, section, engine_version)
);

CREATE TABLE answers (
    cache_key       text PRIMARY KEY,
    question        text NOT NULL,
    result          jsonb NOT NULL,
    model           text,
    prompt_version  text NOT NULL,
    is_example      boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_budget (
    day       date NOT NULL,
    provider  text NOT NULL,
    purpose   text NOT NULL,
    used      int NOT NULL,
    PRIMARY KEY (day, provider, purpose)
);

CREATE TABLE ai_calls (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                 timestamptz NOT NULL DEFAULT now(),
    provider           text NOT NULL,
    model              text NOT NULL,
    purpose            text NOT NULL,
    outcome            text NOT NULL,
    latency_ms         int NOT NULL,
    prompt_tokens      int,
    completion_tokens  int
);

CREATE TABLE model_catalogue (
    model          text PRIMARY KEY,
    is_free        boolean NOT NULL,
    structured     boolean NOT NULL,
    expires_on     date,
    checked_at     timestamptz NOT NULL DEFAULT now()
);

-- `who` is a keyed hash that changes every day, never an address.
CREATE TABLE rate_limits (
    bucket        text NOT NULL,
    who           text NOT NULL,
    window_start  timestamptz NOT NULL,
    hits          int NOT NULL,
    PRIMARY KEY (bucket, who, window_start)
);

CREATE TABLE index_runs (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL,
    started_at   timestamptz NOT NULL DEFAULT now(),
    finished_at  timestamptz,
    detail       jsonb NOT NULL DEFAULT '{}'
);
