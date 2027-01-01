-- Runs: a run is one extractor invocation, possibly many pages (one raw.fetches row per page).
-- raw.runs holds only runs that wrote a manifest, i.e. every page was fetched.
--   complete = true   the run covered everything: a job missing from it really was missing
--   complete = false  the run hit max_pages: observations only, proves nothing about missing jobs
-- Safe to re-run.

ALTER TABLE raw.fetches ADD COLUMN IF NOT EXISTS run_id text;
ALTER TABLE raw.fetches ADD COLUMN IF NOT EXISTS page   integer;

CREATE TABLE IF NOT EXISTS raw.runs (
    source       text        NOT NULL,
    run_id       text        NOT NULL,
    started_at   timestamptz NOT NULL,
    finished_at  timestamptz NOT NULL,
    pages        integer     NOT NULL,
    complete     boolean     NOT NULL,
    loaded_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (source, run_id)
);

-- Backfill rows loaded before runs existed: each old file was a whole, successful fetch.
-- Its run id is the file name without extension, e.g. 20261231T122552Z.
UPDATE raw.fetches
SET run_id = regexp_replace(data_file, '\.[^.]+$', ''), page = 1
WHERE run_id IS NULL;

INSERT INTO raw.runs (source, run_id, started_at, finished_at, pages, complete)
SELECT source, run_id, fetched_at, fetched_at, 1, true
FROM raw.fetches
WHERE run_id = regexp_replace(data_file, '\.[^.]+$', '')   -- old-style files only
ON CONFLICT (source, run_id) DO NOTHING;

ALTER TABLE raw.fetches ALTER COLUMN run_id SET NOT NULL;
ALTER TABLE raw.fetches ALTER COLUMN page   SET NOT NULL;

CREATE INDEX IF NOT EXISTS fetches_source_run_idx ON raw.fetches (source, run_id);
