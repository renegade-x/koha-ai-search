"""CatalogIndexer: builds and maintains the semantic index from public catalog fields only.

Rules enforced here:
  * Only allowlisted public fields are read (title, subtitle, author, subjects, summary).
    The repository also refuses any column outside its public list.
  * Suppressed records are never indexed.
  * Records whose public text is shorter than min_text_chars are skipped and counted;
    they stay searchable lexically.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from kohasearch.ai.provider import EmbeddingProvider, validate_embeddings
from kohasearch.ai.registry import register_model
from kohasearch.ai.vector_store import VectorStore
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.sidecar.repositories import SidecarRepository

# Fixed text template. Field order never changes, so the same record always gives the
# same text. Labels help the model tell fields apart.
_TEMPLATE_PARTS = (
    ("title", "Title"),
    ("subtitle", "Subtitle"),
    ("author", "Author"),
    ("subjects", "Subjects"),
    ("summary", "Summary"),
)


def build_record_text(record: dict, allowlist: tuple[str, ...], max_chars: int) -> str:
    """Join the allowlisted fields of one record into one text, in a fixed order.

    Any key in record that is not in the allowlist (for example private_note) is ignored.
    """
    parts: list[str] = []
    for key, label in _TEMPLATE_PARTS:
        if key not in allowlist:
            continue
        value = str(record.get(key) or "").strip()
        if value:
            parts.append(f"{label}: {value}.")
    return " ".join(parts)[:max_chars]


@dataclass
class IndexBuildReport:
    """Counts and timing of one full build."""

    model_version: str
    indexed: int = 0
    skipped_short: int = 0
    skipped_short_ids: list[int] = field(default_factory=list)
    seconds: float = 0.0


class CatalogIndexer:
    """Full rebuild, incremental update of one record, and delete."""

    def __init__(
        self,
        catalog: CatalogRepository,
        provider: EmbeddingProvider,
        sidecar: SidecarRepository,
        vector_dir: Path,
        allowlist: list[str],
        min_text_chars: int = 25,
        max_text_chars: int = 2000,
        batch_size: int = 64,
    ) -> None:
        self.catalog = catalog
        self.provider = provider
        self.sidecar = sidecar
        self.vector_dir = vector_dir
        self.allowlist = tuple(allowlist)
        self.min_text_chars = min_text_chars
        self.max_text_chars = max_text_chars
        self.batch_size = batch_size

    def _text(self, record: dict) -> str | None:
        """Record text, or None if it is too short to embed meaningfully."""
        text = build_record_text(record, self.allowlist, self.max_text_chars)
        content = text.replace("Title:", "").replace("Author:", "").strip()
        return text if len(content) >= self.min_text_chars else None

    def _embed_batch(self, texts: list[str], dimension: int) -> list[list[float]]:
        vectors = self.provider.embed(texts)
        return validate_embeddings(vectors, len(texts), dimension)

    def rebuild(self) -> tuple[VectorStore, IndexBuildReport]:
        """Embed every visible-candidate record and replace the store and CatalogVector."""
        start = time.perf_counter()
        info = register_model(self.sidecar, self.provider)
        report = IndexBuildReport(model_version=info.version)
        ids: list[int] = []
        texts: list[str] = []
        for record in self.catalog.iter_index_records(self.allowlist, include_suppressed=False):
            text = self._text(record)
            if text is None:
                report.skipped_short += 1
                report.skipped_short_ids.append(int(record["biblionumber"]))
                continue
            ids.append(int(record["biblionumber"]))
            texts.append(text)

        vectors: list[list[float]] = []
        for offset in range(0, len(texts), self.batch_size):
            vectors.extend(
                self._embed_batch(texts[offset : offset + self.batch_size], info.dimension)
            )

        store = VectorStore(info.dimension, info.version, info.name)
        store.replace_all(ids, vectors)
        report.indexed = len(ids)
        report.seconds = round(time.perf_counter() - start, 3)
        store.built_at = datetime.now(UTC).isoformat(timespec="seconds")
        store.build_seconds = report.seconds
        store.save(self.vector_dir)
        blobs = [
            (bib, np.asarray(vec, dtype="<f4").tobytes())
            for bib, vec in zip(ids, vectors, strict=True)
        ]
        self.sidecar.replace_vectors(info.version, blobs)
        return store, report

    def update(self, store: VectorStore, biblionumber: int) -> str:
        """Re-embed one record after a catalog change. Returns 'updated', 'deleted' or 'skipped'."""
        info = self.provider.info()
        store.check_compatible(info.version, info.dimension)
        record = self.catalog.get_index_record(biblionumber, self.allowlist)
        if record is None or record.get("opac_suppressed"):
            self.delete(store, biblionumber)
            return "deleted"
        text = self._text(record)
        if text is None:
            self.delete(store, biblionumber)
            return "skipped"
        vector = self._embed_batch([text], info.dimension)[0]
        store.upsert(biblionumber, vector)
        store.save(self.vector_dir)
        self.sidecar.upsert_vector(
            biblionumber, info.version, np.asarray(vector, dtype="<f4").tobytes()
        )
        return "updated"

    def delete(self, store: VectorStore, biblionumber: int) -> None:
        """Remove one record from the store and from CatalogVector."""
        store.delete(biblionumber)
        store.save(self.vector_dir)
        self.sidecar.delete_vector(biblionumber)
