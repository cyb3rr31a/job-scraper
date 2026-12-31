-- One row per raw file fetched from a source, loaded exactly as received.
-- Splitting a payload into individual jobs happens later, in dbt staging models.
-- Safe to re-run (IF NOT EXISTS).
CREATE TABLE IF NOT EXISTS raw.fetches (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source        text        NOT NULL,   -- e.g. 'remotive'
    data_file     text        NOT NULL,   -- file name inside raw/<source>/
    sha256        text        NOT NULL,   -- hash of the file bytes, verified on load
    fetched_at    timestamptz NOT NULL,   -- when we fetched it (not when we loaded it)
    url           text        NOT NULL,
    params        jsonb,
    status_code   integer     NOT NULL,
    content_type  text,
    size_bytes    integer     NOT NULL,
    payload       jsonb,                  -- JSON responses
    payload_text  text,                   -- XML / HTML responses, kept as text
    loaded_at     timestamptz NOT NULL DEFAULT now(),

    -- Idempotency key: the same file can only be loaded once.
    -- Not the hash: identical content fetched on a later day is still a separate observation.
    CONSTRAINT fetches_source_file_key UNIQUE (source, data_file),
    -- Exactly one payload column is filled.
    CONSTRAINT fetches_one_payload CHECK ((payload IS NOT NULL) <> (payload_text IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS fetches_source_fetched_idx ON raw.fetches (source, fetched_at DESC);
