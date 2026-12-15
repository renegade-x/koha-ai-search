"""Lexical baselines that simulate documented Koha search behaviour (no AI).

Baseline A, "Default Koha-like": lowercase tokens, all terms combined with AND over the
configured fields (title, author, subjects by default). This models the behaviour the
Koha Manual 25.11 "Basic searching" section documents (multiple terms are joined with
AND). It does NOT reproduce Koha's Zebra or Elasticsearch internals or Koha's ranking;
ordering here is SQLite FTS5 bm25 with biblionumber as tie-break.

Baseline B, "Tuned Koha-like (non-AI)": Porter stemming, English stop-word removal,
a small curated synonym list (config/synonyms.yaml) and an AND-to-OR fallback when the
AND query returns fewer than or_fallback_min_results records.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from kohasearch.catalog.repositories import CatalogRepository

_TOKEN = re.compile(r"[a-z0-9]+")

# Small English stop-word list for baseline B (closed-class words only).
STOP_WORDS = frozenset(
    "a an and are as at be book books by for from how i in into is it its me my of on or "
    "about some something that the their them these this those to was what which with "
    "want looking find any".split()
)


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens. Everything else is a separator, so FTS operators in
    user input can never reach the MATCH expression."""
    return _TOKEN.findall(text.lower())


def load_synonyms(path: Path) -> dict[str, list[str]]:
    """Map each word to its synonym group (including itself)."""
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    mapping: dict[str, list[str]] = {}
    for group in data.get("groups", []):
        words = sorted({str(w).lower() for w in group})
        for word in words:
            mapping[word] = words
    return mapping


class LexicalSearcher:
    """Runs baseline A or B against the catalog FTS tables."""

    def __init__(
        self,
        catalog: CatalogRepository,
        fields: list[str],
        synonyms: dict[str, list[str]] | None = None,
        or_fallback_min_results: int = 3,
    ) -> None:
        allowed = {"title", "author", "subjects", "summary"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unknown lexical fields: {sorted(unknown)}")
        self.catalog = catalog
        self.fields = list(fields)
        self.synonyms = synonyms or {}
        self.or_min = or_fallback_min_results

    def _column_filter(self) -> str:
        return "{" + " ".join(self.fields) + "}"

    def search_a(self, query: str, limit: int) -> list[int]:
        """Baseline A: every token must match (AND)."""
        tokens = tokenize(query)
        if not tokens:
            return []
        match = f"{self._column_filter()} : " + " AND ".join(f'"{t}"' for t in tokens)
        return self.catalog.fts_search("biblio_fts", match, limit)

    def _term(self, token: str) -> str:
        group = self.synonyms.get(token)
        if not group:
            return f'"{token}"'
        return "(" + " OR ".join(f'"{w}"' for w in group) + ")"

    def search_b(self, query: str, limit: int) -> list[int]:
        """Baseline B: stems + stop words + synonyms; AND first, then OR to fill up."""
        tokens = tokenize(query)
        content = [t for t in tokens if t not in STOP_WORDS] or tokens
        if not content:
            return []
        terms = [self._term(t) for t in dict.fromkeys(content)]
        prefix = f"{self._column_filter()} : "
        results = self.catalog.fts_search("biblio_fts_stem", prefix + " AND ".join(terms), limit)
        if len(results) < self.or_min and len(terms) > 1:
            or_results = self.catalog.fts_search(
                "biblio_fts_stem", prefix + " OR ".join(terms), limit
            )
            seen = set(results)
            results += [r for r in or_results if r not in seen]
        return results[:limit]

    def search(self, stream: str, query: str, limit: int) -> list[int]:
        """Dispatch by stream name 'A' or 'B'."""
        if stream == "A":
            return self.search_a(query, limit)
        if stream == "B":
            return self.search_b(query, limit)
        raise ValueError(f"Unknown lexical stream {stream}")
