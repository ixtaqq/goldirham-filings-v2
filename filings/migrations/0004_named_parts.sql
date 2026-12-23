-- Parser v2.3 differs from v2.2 only for quarterly reports that were kept whole. Every other
-- filing would come out the same, so mark it current. Storing it again would throw away its
-- embeddings, which take days of free quota to make.
UPDATE filings SET parser_version = 'v2.3'
WHERE parser_version = 'v2.2'
  AND NOT (form = '10-Q' AND EXISTS (
    SELECT 1 FROM sections WHERE sections.accession = filings.accession AND item = 'all'
  ));
