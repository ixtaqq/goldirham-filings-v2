-- Some models always think before answering. For the rest we switch thinking off, which
-- cut a live answer from about 45 seconds to about 5 (docs/decisions.md).
ALTER TABLE model_catalogue ADD COLUMN always_thinks boolean NOT NULL DEFAULT false;
-- Only a cache. The next call fills it again, with the new column.
DELETE FROM model_catalogue;
