-- documents: one row per source document (a GOV.UK page, a caseworker PDF, or the whole
-- BNA 1981 XML). Raw + converted file paths are kept so the chunk/markdown layer can
-- always be rebuilt from the originals without re-fetching anything.
CREATE TABLE IF NOT EXISTS documents (
    doc_id          TEXT PRIMARY KEY,
    doc_type        TEXT NOT NULL,       -- 'govuk_guidance' | 'caseworker_pdf' | 'legislation'
    title           TEXT NOT NULL,
    source_url      TEXT NOT NULL,
    version         TEXT,                -- doc_type-specific "as of" marker, see ingestion/*.py
    published_date  TEXT,
    local_raw_path  TEXT,
    local_markdown_path TEXT,
    downloaded_at   TEXT
);

-- chunks: source_url/doc_type/version/published_date/section_path are denormalized onto
-- every row (not just joined via doc_id) so each chunk is independently self-describing -
-- required for citations, the as-of-date filter (Week 4) and version-diff questions
-- (Week 5) to work without a join back to `documents`.
CREATE TABLE IF NOT EXISTS chunks (
    chunk_id        TEXT PRIMARY KEY,
    doc_id          TEXT NOT NULL REFERENCES documents (doc_id),
    strategy        TEXT NOT NULL,       -- 'fixed_length' | 'header_hierarchy'
    order_index     INTEGER NOT NULL,
    section_path    TEXT,
    is_table        INTEGER NOT NULL DEFAULT 0,
    text            TEXT NOT NULL,
    source_url      TEXT NOT NULL,
    doc_type        TEXT NOT NULL,
    version         TEXT,
    published_date  TEXT
);

CREATE INDEX IF NOT EXISTS idx_chunks_doc_strategy
    ON chunks (doc_id, strategy);

CREATE TABLE IF NOT EXISTS eval_results (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL,
    question_id     TEXT NOT NULL,
    metric_name     TEXT NOT NULL,
    metric_value    REAL,
    recorded_at     TEXT NOT NULL
);
