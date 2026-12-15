"""Data access for the AI sidecar store (separate SQLite file)."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utc_now() -> datetime:
    """Current UTC time (one function so tests can reason about time)."""
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    """ISO-8601 text with seconds precision, always UTC."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def new_id() -> str:
    """Random UUID4 string used for every sidecar primary key."""
    return str(uuid.uuid4())


@dataclass(frozen=True)
class CandidateRow:
    """One SearchCandidate to store."""

    biblionumber: int
    rank: int
    source: str
    similarity: float | None
    uncertainty_band: str | None


def connect_sidecar(path: Path) -> sqlite3.Connection:
    """Open (and create if needed) the sidecar database."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.commit()
    return conn


class SidecarRepository:
    """All reads and writes of ModelRegistry, CatalogVector, SearchRun, SearchCandidate,
    SearchFeedback and ReviewDecision."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()

    # ---------------- ModelRegistry and CatalogVector ----------------

    def upsert_model(self, model_version: str, name: str, dimension: int, checksum: str) -> None:
        """Record an approved model version (approved_at = now)."""
        with self._lock:
            self._conn.execute(
                "INSERT INTO ModelRegistry(model_version, name, dimension, checksum, approved_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(model_version) DO UPDATE SET "
                "checksum = excluded.checksum, approved_at = excluded.approved_at",
                (model_version, name, dimension, checksum, iso(utc_now())),
            )
            self._conn.commit()

    def get_model(self, model_version: str) -> dict | None:
        """One ModelRegistry row, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM ModelRegistry WHERE model_version = ?", (model_version,)
            ).fetchone()
        return dict(row) if row else None

    def replace_vectors(self, model_version: str, rows: list[tuple[int, bytes]]) -> None:
        """Full rebuild: delete all CatalogVector rows and insert the new ones."""
        now = iso(utc_now())
        with self._lock:
            self._conn.execute("DELETE FROM CatalogVector")
            self._conn.executemany(
                "INSERT INTO CatalogVector(biblionumber, model_version, embedding, indexed_at) "
                "VALUES (?, ?, ?, ?)",
                [(bib, model_version, blob, now) for bib, blob in rows],
            )
            self._conn.commit()

    def upsert_vector(self, biblionumber: int, model_version: str, blob: bytes) -> None:
        """Insert or replace one CatalogVector row."""
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO CatalogVector(biblionumber, model_version, embedding, "
                "indexed_at) VALUES (?, ?, ?, ?)",
                (biblionumber, model_version, blob, iso(utc_now())),
            )
            self._conn.commit()

    def delete_vector(self, biblionumber: int) -> None:
        """Remove one CatalogVector row."""
        with self._lock:
            self._conn.execute("DELETE FROM CatalogVector WHERE biblionumber = ?", (biblionumber,))
            self._conn.commit()

    def vector_versions(self) -> dict[str, int]:
        """Count of CatalogVector rows per model_version."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT model_version, count(*) AS n FROM CatalogVector GROUP BY model_version"
            ).fetchall()
        return {r["model_version"]: int(r["n"]) for r in rows}

    # ---------------- SearchRun and SearchCandidate ----------------

    def insert_run(
        self,
        run_id: str,
        query_hash: str,
        method: str,
        status: str,
        model_version: str | None,
        retention_days: int,
        candidates: list[CandidateRow],
    ) -> dict[int, str]:
        """Store one run and its candidates in one transaction. Returns {biblionumber: id}."""
        created = utc_now()
        ids: dict[int, str] = {}
        with self._lock:
            self._conn.execute(
                "INSERT INTO SearchRun(run_id, query_hash, method, status, created_at, "
                "expires_at, model_version) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    query_hash,
                    method,
                    status,
                    iso(created),
                    iso(created + timedelta(days=retention_days)),
                    model_version,
                ),
            )
            for cand in candidates:
                candidate_id = new_id()
                ids[cand.biblionumber] = candidate_id
                self._conn.execute(
                    "INSERT INTO SearchCandidate(candidate_id, run_id, biblionumber, rank, "
                    "source, similarity, uncertainty_band) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        candidate_id,
                        run_id,
                        cand.biblionumber,
                        cand.rank,
                        cand.source,
                        cand.similarity,
                        cand.uncertainty_band,
                    ),
                )
            self._conn.commit()
        return ids

    def get_run(self, run_id: str) -> dict | None:
        """One SearchRun row, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM SearchRun WHERE run_id = ?", (run_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_candidates(self, run_id: str) -> list[dict]:
        """Candidates of one run ordered by rank."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM SearchCandidate WHERE run_id = ? ORDER BY rank", (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_candidate(self, candidate_id: str) -> dict | None:
        """One candidate joined with its run's query_hash and model_version."""
        with self._lock:
            row = self._conn.execute(
                "SELECT c.*, r.query_hash, r.model_version, r.created_at AS run_created_at "
                "FROM SearchCandidate c JOIN SearchRun r ON r.run_id = c.run_id "
                "WHERE c.candidate_id = ?",
                (candidate_id,),
            ).fetchone()
        return dict(row) if row else None

    # ---------------- Feedback and review ----------------

    def insert_feedback(self, run_id: str, biblionumber: int, vote: str) -> str:
        """Store a useful / not useful vote. The run must exist."""
        if self.get_run(run_id) is None:
            raise KeyError(f"unknown run {run_id}")
        feedback_id = new_id()
        with self._lock:
            self._conn.execute(
                "INSERT INTO SearchFeedback(feedback_id, run_id, biblionumber, vote, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (feedback_id, run_id, biblionumber, vote, iso(utc_now())),
            )
            self._conn.commit()
        return feedback_id

    def feedback_for_run(self, run_id: str) -> list[dict]:
        """All feedback rows of one run."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM SearchFeedback WHERE run_id = ? ORDER BY created_at", (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def pending_candidates(self, limit: int = 50) -> list[dict]:
        """Semantic-only medium-band candidates with no accept/reject decision yet."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.*, r.created_at AS run_created_at, r.model_version "
                "FROM SearchCandidate c JOIN SearchRun r ON r.run_id = c.run_id "
                "WHERE c.source = 'semantic' AND c.uncertainty_band = 'medium' "
                "AND NOT EXISTS (SELECT 1 FROM ReviewDecision d WHERE d.candidate_id = "
                "c.candidate_id AND d.outcome IN ('accepted', 'rejected')) "
                "ORDER BY r.created_at DESC, c.rank LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def insert_decision(
        self, candidate_id: str, outcome: str, note: str | None, reviewer_id: str
    ) -> str:
        """Store one ReviewDecision."""
        decision_id = new_id()
        with self._lock:
            self._conn.execute(
                "INSERT INTO ReviewDecision(decision_id, candidate_id, outcome, note, "
                "reviewer_id, reviewed_at) VALUES (?, ?, ?, ?, ?, ?)",
                (decision_id, candidate_id, outcome, note, reviewer_id, iso(utc_now())),
            )
            self._conn.commit()
        return decision_id

    def decisions_for_candidate(self, candidate_id: str) -> list[dict]:
        """Decisions on one candidate, oldest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM ReviewDecision WHERE candidate_id = ? ORDER BY reviewed_at, rowid",
                (candidate_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def review_outcomes_for_hash(self, query_hash: str) -> dict[int, str]:
        """Latest accept/reject decision per biblionumber for an identical earlier query."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.biblionumber, d.outcome FROM ReviewDecision d "
                "JOIN SearchCandidate c ON c.candidate_id = d.candidate_id "
                "JOIN SearchRun r ON r.run_id = c.run_id "
                "WHERE r.query_hash = ? AND d.outcome IN ('accepted', 'rejected') "
                "ORDER BY d.reviewed_at, d.rowid",
                (query_hash,),
            ).fetchall()
        outcomes: dict[int, str] = {}
        for r in rows:
            outcomes[int(r["biblionumber"])] = r["outcome"]  # later rows overwrite earlier
        return outcomes

    def latest_decision_for_biblio(self, biblionumber: int) -> dict | None:
        """Most recent decision about this record (for the detail page 'why shown' line)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT d.* FROM ReviewDecision d JOIN SearchCandidate c "
                "ON c.candidate_id = d.candidate_id WHERE c.biblionumber = ? "
                "ORDER BY d.reviewed_at DESC, d.rowid DESC LIMIT 1",
                (biblionumber,),
            ).fetchone()
        return dict(row) if row else None

    # ---------------- Retention ----------------

    def purge_expired(self, now: datetime, review_days: int) -> dict[str, int]:
        """Delete expired data. Order matters because of foreign keys:

        1. ReviewDecision older than review_days.
        2. SearchFeedback of runs whose expires_at has passed.
        3. SearchCandidate of expired runs, except those a remaining decision still refers to.
        4. Expired SearchRun rows that no longer have candidates.
        """
        now_text = iso(now)
        review_cutoff = iso(now - timedelta(days=review_days))
        counts: dict[str, int] = {}
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM ReviewDecision WHERE reviewed_at < ?", (review_cutoff,)
            )
            counts["ReviewDecision"] = cur.rowcount
            cur = self._conn.execute(
                "DELETE FROM SearchFeedback WHERE run_id IN "
                "(SELECT run_id FROM SearchRun WHERE expires_at < ?)",
                (now_text,),
            )
            counts["SearchFeedback"] = cur.rowcount
            cur = self._conn.execute(
                "DELETE FROM SearchCandidate WHERE run_id IN "
                "(SELECT run_id FROM SearchRun WHERE expires_at < ?) AND candidate_id NOT IN "
                "(SELECT candidate_id FROM ReviewDecision)",
                (now_text,),
            )
            counts["SearchCandidate"] = cur.rowcount
            cur = self._conn.execute(
                "DELETE FROM SearchRun WHERE expires_at < ? AND run_id NOT IN "
                "(SELECT run_id FROM SearchCandidate)",
                (now_text,),
            )
            counts["SearchRun"] = cur.rowcount
            self._conn.commit()
        return counts

    def table_counts(self) -> dict[str, int]:
        """Row count per sidecar table (for tests and status pages)."""
        tables = (
            "ModelRegistry",
            "CatalogVector",
            "SearchRun",
            "SearchCandidate",
            "SearchFeedback",
            "ReviewDecision",
        )
        with self._lock:
            return {
                t: int(self._conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0])  # noqa: S608
                for t in tables
            }
