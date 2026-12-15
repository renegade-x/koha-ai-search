-- AI sidecar store (data/processed/sidecar.sqlite). Separate from the catalog so the
-- catalog (the Koha side) stays the source of truth and is never written by search.
-- Entity names follow Assignment 2 exactly. biblionumber is a LOGICAL link: the
-- application checks it against the catalog database; it is not a cross-database FK.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ModelRegistry (
    model_version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    checksum TEXT NOT NULL,
    approved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS CatalogVector (
    biblionumber INTEGER PRIMARY KEY,               -- logical link to catalog biblio
    model_version TEXT NOT NULL REFERENCES ModelRegistry(model_version),
    embedding BLOB NOT NULL,                        -- float32 little-endian bytes
    indexed_at TEXT NOT NULL
);

-- model_version is an ADDITION to the Assignment 2 fields (needed for REQ-10 / R06),
-- documented in docs/DECISIONS.md. query_hash is a salted SHA-256; no raw query text.
CREATE TABLE IF NOT EXISTS SearchRun (
    run_id TEXT PRIMARY KEY,
    query_hash TEXT NOT NULL,
    method TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    model_version TEXT
);
CREATE INDEX IF NOT EXISTS idx_searchrun_hash ON SearchRun(query_hash);

CREATE TABLE IF NOT EXISTS SearchCandidate (
    candidate_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES SearchRun(run_id),
    biblionumber INTEGER NOT NULL,                  -- logical link
    rank INTEGER NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('lexical', 'semantic', 'both')),
    similarity REAL,
    uncertainty_band TEXT CHECK (uncertainty_band IN ('high', 'medium', 'low'))
);
CREATE INDEX IF NOT EXISTS idx_candidate_run ON SearchCandidate(run_id);

CREATE TABLE IF NOT EXISTS SearchFeedback (
    feedback_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES SearchRun(run_id),
    biblionumber INTEGER NOT NULL,                  -- logical link
    vote TEXT NOT NULL CHECK (vote IN ('useful', 'not_useful')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ReviewDecision (
    decision_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL REFERENCES SearchCandidate(candidate_id),
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'note_edited', 'regenerated')),
    note TEXT,
    reviewer_id TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);
