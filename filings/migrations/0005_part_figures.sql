-- Figures for one part of a company, such as AWS, read from the filing itself. They have
-- their own table, so a part's figure can never be picked up as the company's total.
CREATE TABLE part_facts (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    accession      text NOT NULL REFERENCES filings (accession) ON DELETE CASCADE,
    concept        text NOT NULL,
    segment        text NOT NULL,
    product        text NOT NULL,
    names          text[] NOT NULL CHECK (cardinality(names) > 0),
    unit           text NOT NULL,
    period_start   date,
    period_end     date NOT NULL,
    value          numeric NOT NULL,
    CHECK (segment <> '' OR product <> '')
);
CREATE INDEX part_facts_by_filing ON part_facts (accession);

-- Which version of the reader stored a filing's parts. Empty means not read yet. It is kept
-- apart from parser_version, so reading the parts never throws away passages or embeddings.
ALTER TABLE filings ADD COLUMN parts_version text;

GRANT SELECT ON part_facts TO filings_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON part_facts TO filings_ingest;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO filings_ingest;
