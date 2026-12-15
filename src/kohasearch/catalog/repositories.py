"""Read-only repository over the simulated Koha catalog."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field

# Columns of biblio that may ever be read for indexing. private_note is deliberately absent.
PUBLIC_BIBLIO_COLUMNS = ("title", "subtitle", "author", "subjects", "summary")


@dataclass(frozen=True)
class ItemFacts:
    """The item fields that matter for OPAC visibility."""

    homebranch: str
    itype: str
    withdrawn: bool


@dataclass(frozen=True)
class VisibilityFacts:
    """Everything the VisibilityValidator needs to decide about one biblio."""

    biblionumber: int
    opac_suppressed: bool
    items: tuple[ItemFacts, ...] = field(default_factory=tuple)


class CatalogRepository:
    """Data access for biblio, items and branches. Never writes to the catalog."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()  # one sqlite connection shared across threads

    def _query(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def count_biblios(self) -> int:
        """Number of bibliographic records."""
        return int(self._query("SELECT count(*) FROM biblio")[0][0])

    def branches(self) -> list[tuple[str, str]]:
        """All branches as (branchcode, branchname)."""
        rows = self._query("SELECT branchcode, branchname FROM branches ORDER BY branchcode")
        return [(r["branchcode"], r["branchname"]) for r in rows]

    def get_records(self, biblionumbers: list[int]) -> dict[int, dict]:
        """Public display fields for the given ids (missing ids are left out)."""
        if not biblionumbers:
            return {}
        marks = ",".join("?" for _ in biblionumbers)
        rows = self._query(
            f"SELECT biblionumber, title, subtitle, author, subjects, summary "  # noqa: S608
            f"FROM biblio WHERE biblionumber IN ({marks})",
            list(biblionumbers),
        )
        return {int(r["biblionumber"]): dict(r) for r in rows}

    def get_items(self, biblionumber: int) -> list[dict]:
        """Items of one record with branch names (for the detail page)."""
        rows = self._query(
            "SELECT i.itemnumber, i.barcode, i.homebranch, b.branchname, i.itype, "
            "i.notforloan, i.withdrawn FROM items i JOIN branches b "
            "ON b.branchcode = i.homebranch WHERE i.biblionumber = ? ORDER BY i.itemnumber",
            (biblionumber,),
        )
        return [dict(r) for r in rows]

    def get_visibility_facts(self, biblionumbers: list[int]) -> dict[int, VisibilityFacts]:
        """Suppression flag and items for each existing id. Unknown ids are absent."""
        if not biblionumbers:
            return {}
        marks = ",".join("?" for _ in biblionumbers)
        bib_rows = self._query(
            f"SELECT biblionumber, opac_suppressed FROM biblio "  # noqa: S608
            f"WHERE biblionumber IN ({marks})",
            list(biblionumbers),
        )
        item_rows = self._query(
            f"SELECT biblionumber, homebranch, itype, withdrawn FROM items "  # noqa: S608
            f"WHERE biblionumber IN ({marks}) ORDER BY itemnumber",
            list(biblionumbers),
        )
        items: dict[int, list[ItemFacts]] = {}
        for r in item_rows:
            items.setdefault(int(r["biblionumber"]), []).append(
                ItemFacts(r["homebranch"], r["itype"], bool(r["withdrawn"]))
            )
        return {
            int(r["biblionumber"]): VisibilityFacts(
                biblionumber=int(r["biblionumber"]),
                opac_suppressed=bool(r["opac_suppressed"]),
                items=tuple(items.get(int(r["biblionumber"]), [])),
            )
            for r in bib_rows
        }

    def iter_index_records(
        self, fields: tuple[str, ...], include_suppressed: bool = False
    ) -> Iterator[dict]:
        """Yield {biblionumber, <allowlisted fields>} in biblionumber order.

        Only columns that are both in the caller's allowlist and in PUBLIC_BIBLIO_COLUMNS
        are selected, so a private column can never be read even by mistake.
        """
        columns = [c for c in fields if c in PUBLIC_BIBLIO_COLUMNS]
        select = ", ".join(["biblionumber", *columns])
        where = "" if include_suppressed else "WHERE opac_suppressed = 0"
        rows = self._query(f"SELECT {select} FROM biblio {where} ORDER BY biblionumber")  # noqa: S608
        for r in rows:
            yield dict(r)

    def get_index_record(self, biblionumber: int, fields: tuple[str, ...]) -> dict | None:
        """One record's allowlisted fields plus its suppression flag (for incremental updates)."""
        columns = [c for c in fields if c in PUBLIC_BIBLIO_COLUMNS]
        select = ", ".join(["biblionumber", "opac_suppressed", *columns])
        rows = self._query(
            f"SELECT {select} FROM biblio WHERE biblionumber = ?",  # noqa: S608
            (biblionumber,),
        )
        return dict(rows[0]) if rows else None

    def fts_search(self, table: str, match: str, limit: int) -> list[int]:
        """Run an FTS5 MATCH and return ids ordered by bm25 then biblionumber."""
        if table not in ("biblio_fts", "biblio_fts_stem"):
            raise ValueError(f"Unknown FTS table: {table}")
        rows = self._query(
            f"SELECT rowid FROM {table} WHERE {table} MATCH ? "  # noqa: S608
            f"ORDER BY bm25({table}), rowid LIMIT ?",
            (match, limit),
        )
        return [int(r[0]) for r in rows]
