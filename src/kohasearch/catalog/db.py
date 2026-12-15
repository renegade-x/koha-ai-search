"""SQLite access for the simulated Koha catalog (data/processed/catalog.sqlite).

This is a simplified, faithful simulation of a few Koha 25.11 tables, not Koha itself.
Column names follow the Koha schema where a Koha column exists. Every simplification
is listed in docs/DATA_CARD.md.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS branches (
    branchcode TEXT PRIMARY KEY,
    branchname TEXT NOT NULL
);

-- Koha biblio. subtitle exists in Koha 25.11. subjects and summary are convenience
-- columns copied from biblio_metadata for indexing (simulation, documented).
-- opac_suppressed simulates the OPAC suppression idea; it is NOT the exact Koha field.
-- private_note is a SYNTHETIC column used only to prove the indexer never reads it.
CREATE TABLE IF NOT EXISTS biblio (
    biblionumber INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    subtitle TEXT,
    author TEXT,
    subjects TEXT,
    summary TEXT,
    opac_suppressed INTEGER NOT NULL DEFAULT 0,
    private_note TEXT
);

-- Koha biblio_metadata. metadata holds JSON text, NOT real MARC.
CREATE TABLE IF NOT EXISTS biblio_metadata (
    id INTEGER PRIMARY KEY,
    biblionumber INTEGER NOT NULL REFERENCES biblio(biblionumber),
    format TEXT NOT NULL,
    metadata TEXT NOT NULL
);

-- Koha items. All rows are SYNTHETIC (Open Library has no holdings).
CREATE TABLE IF NOT EXISTS items (
    itemnumber INTEGER PRIMARY KEY,
    biblionumber INTEGER NOT NULL REFERENCES biblio(biblionumber),
    barcode TEXT NOT NULL UNIQUE,
    homebranch TEXT NOT NULL REFERENCES branches(branchcode),
    itype TEXT NOT NULL,
    notforloan INTEGER NOT NULL DEFAULT 0,
    withdrawn INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_items_biblionumber ON items(biblionumber);

-- Full-text indexes used by the lexical baselines (rowid = biblionumber).
-- biblio_fts: plain tokens (baseline A). biblio_fts_stem: Porter stemming (baseline B).
CREATE VIRTUAL TABLE IF NOT EXISTS biblio_fts USING fts5(
    title, author, subjects, summary, tokenize = 'unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE IF NOT EXISTS biblio_fts_stem USING fts5(
    title, author, subjects, summary, tokenize = 'porter unicode61 remove_diacritics 2'
);
"""


def connect(path: Path, read_only: bool = True) -> sqlite3.Connection:
    """Open the catalog database. Search code always opens it read-only."""
    if read_only:
        if not path.exists():
            raise FileNotFoundError(f"Catalog database not found: {path}. Run make data first.")
        uri = f"file:{path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all catalog tables (used by the build script and test fixtures)."""
    conn.executescript(CATALOG_SCHEMA)
    conn.commit()


def rebuild_fts(conn: sqlite3.Connection) -> None:
    """Refill both FTS tables from biblio. Suppressed records are indexed too:
    visibility is enforced later by VisibilityValidator, as in Koha's OPAC filter."""
    for table in ("biblio_fts", "biblio_fts_stem"):
        conn.execute(f"DELETE FROM {table}")  # noqa: S608 (fixed table names)
        conn.execute(
            f"INSERT INTO {table}(rowid, title, author, subjects, summary) "  # noqa: S608
            "SELECT biblionumber, title || ' ' || coalesce(subtitle, ''), coalesce(author, ''), "
            "coalesce(subjects, ''), coalesce(summary, '') FROM biblio"
        )
    conn.commit()
