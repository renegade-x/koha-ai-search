"""Librarian review queue for tentative AI matches (Pending Review).

Actions write a ReviewDecision row:
  accept      -> outcome 'accepted'; for later searches with the same query hash the record
                 is shown as "AI related (reviewed by librarian)".
  reject      -> outcome 'rejected'; the record is never shown for that query hash.
  edit_note   -> outcome 'note_edited'; keeps the corrected note, candidate stays pending.
  regenerate  -> outcome 'regenerated'; re-embeds the record with the current approved model
                 (CatalogIndexer.update). The raw query is never stored, so the search itself
                 cannot be re-run; the candidate stays pending.
"""

from __future__ import annotations

from collections.abc import Callable

from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.rules.sanitise import sanitise_note
from kohasearch.sidecar.repositories import SidecarRepository

MAX_NOTE_LENGTH = 500


class ReviewError(ValueError):
    """The review action cannot be applied (unknown candidate, not reviewable, bad note)."""


class ReviewQueue:
    """Lists pending candidates and applies reviewer actions."""

    def __init__(
        self,
        sidecar: SidecarRepository,
        catalog: CatalogRepository,
        reindex: Callable[[int], str] | None = None,
    ) -> None:
        self.sidecar = sidecar
        self.catalog = catalog
        self._reindex = reindex

    def list_pending(self, limit: int = 50) -> list[dict]:
        """Pending candidates with title/author and the latest note, newest runs first."""
        rows = self.sidecar.pending_candidates(limit)
        records = self.catalog.get_records([int(r["biblionumber"]) for r in rows])
        result = []
        for row in rows:
            record = records.get(int(row["biblionumber"]), {})
            decisions = self.sidecar.decisions_for_candidate(row["candidate_id"])
            notes = [d["note"] for d in decisions if d["note"]]
            result.append(
                {
                    **row,
                    "title": record.get("title", "(record not found)"),
                    "author": record.get("author") or "",
                    "note": notes[-1] if notes else "",
                }
            )
        return result

    def _reviewable(self, candidate_id: str) -> dict:
        candidate = self.sidecar.get_candidate(candidate_id)
        if candidate is None:
            raise ReviewError("unknown candidate")
        if candidate["source"] != "semantic":
            raise ReviewError("only AI (semantic-only) candidates can be reviewed")
        return candidate

    @staticmethod
    def _clean_note(note: str | None) -> str | None:
        if note is None:
            return None
        if len(note) > MAX_NOTE_LENGTH:
            raise ReviewError(f"note must be at most {MAX_NOTE_LENGTH} characters")
        return sanitise_note(note) or None

    def accept(self, candidate_id: str, reviewer_id: str, note: str | None = None) -> str:
        """Approve the match. Returns the decision id."""
        self._reviewable(candidate_id)
        return self.sidecar.insert_decision(
            candidate_id, "accepted", self._clean_note(note), reviewer_id
        )

    def reject(self, candidate_id: str, reviewer_id: str, note: str | None = None) -> str:
        """Reject the match so it is not applied. Returns the decision id."""
        self._reviewable(candidate_id)
        return self.sidecar.insert_decision(
            candidate_id, "rejected", self._clean_note(note), reviewer_id
        )

    def edit_note(self, candidate_id: str, reviewer_id: str, note: str) -> str:
        """Store a corrected note. Returns the decision id."""
        self._reviewable(candidate_id)
        clean = self._clean_note(note)
        if not clean:
            raise ReviewError("note must not be empty")
        return self.sidecar.insert_decision(candidate_id, "note_edited", clean, reviewer_id)

    def regenerate(self, candidate_id: str, reviewer_id: str) -> str:
        """Re-embed the record with the current model and record the action."""
        candidate = self._reviewable(candidate_id)
        status = "reindex not configured"
        if self._reindex is not None:
            status = self._reindex(int(candidate["biblionumber"]))
        return self.sidecar.insert_decision(
            candidate_id, "regenerated", f"record vector {status}", reviewer_id
        )
