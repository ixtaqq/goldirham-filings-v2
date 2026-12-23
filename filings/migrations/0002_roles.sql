-- Group roles. The owner creates one login per service and grants it the matching role
-- (docs/runbook.md). The website and MCP server can read filings but never change them.
-- A later migration that adds a table must grant access to it here too.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'filings_app') THEN
        CREATE ROLE filings_app NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'filings_ingest') THEN
        CREATE ROLE filings_ingest NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO filings_app, filings_ingest;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO filings_app;
GRANT INSERT, UPDATE ON
    query_embeddings, comparisons, answers, ai_budget, ai_calls, model_catalogue, rate_limits
    TO filings_app;
GRANT DELETE ON rate_limits TO filings_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO filings_ingest;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO filings_app, filings_ingest;
