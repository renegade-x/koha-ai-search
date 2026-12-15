"""VectorStore: a small numpy-based vector index persisted to disk.

Files in the store directory:
    vectors.npy  float32 matrix, one L2-normalised row per record
    ids.npy      int64 biblionumbers, same order as the rows
    meta.json    model_version, model_name, dimension, count, built_at, build_seconds

This store is the serving copy of the vectors. The CatalogVector table in the sidecar
database is the record of which biblionumber was embedded with which model_version
(it holds a copy of each embedding as a BLOB). Both are written by CatalogIndexer.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class StaleIndexError(RuntimeError):
    """The stored vectors were built with a different model_version or dimension."""

    reason_code = "stale_index"


@dataclass(frozen=True)
class StoreMeta:
    """Metadata describing how the stored vectors were built."""

    model_version: str
    model_name: str
    dimension: int
    count: int
    built_at: str
    build_seconds: float


class VectorStore:
    """In-memory matrix with exact cosine search (dot product of normalised vectors)."""

    def __init__(self, dimension: int, model_version: str, model_name: str = "") -> None:
        self.dimension = dimension
        self.model_version = model_version
        self.model_name = model_name
        self.built_at = ""
        self.build_seconds = 0.0
        self._ids = np.zeros(0, dtype=np.int64)
        self._matrix = np.zeros((0, dimension), dtype=np.float32)
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return int(self._ids.shape[0])

    @property
    def ids(self) -> list[int]:
        """Stored biblionumbers."""
        return [int(i) for i in self._ids]

    @staticmethod
    def _normalise(matrix: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (matrix / norms).astype(np.float32)

    def replace_all(self, ids: list[int], vectors: list[list[float]]) -> None:
        """Replace every stored vector (full rebuild)."""
        matrix = np.asarray(vectors, dtype=np.float32).reshape(len(ids), self.dimension)
        with self._lock:
            order = np.argsort(np.asarray(ids, dtype=np.int64), kind="stable")
            self._ids = np.asarray(ids, dtype=np.int64)[order]
            self._matrix = self._normalise(matrix)[order]

    def upsert(self, biblionumber: int, vector: list[float]) -> None:
        """Insert or replace one record's vector (incremental update)."""
        row = self._normalise(np.asarray([vector], dtype=np.float32).reshape(1, self.dimension))
        with self._lock:
            hits = np.where(self._ids == biblionumber)[0]
            if hits.size:
                self._matrix[hits[0]] = row[0]
            else:
                self._ids = np.append(self._ids, np.int64(biblionumber))
                self._matrix = np.vstack([self._matrix, row])

    def delete(self, biblionumber: int) -> bool:
        """Remove one record's vector. Returns True if it existed."""
        with self._lock:
            keep = self._ids != biblionumber
            existed = bool((~keep).any())
            self._ids = self._ids[keep]
            self._matrix = self._matrix[keep]
        return existed

    def search(self, query_vector: list[float], top_k: int) -> list[tuple[int, float]]:
        """Top-k (biblionumber, cosine similarity), highest first; ties by lower id."""
        if len(self) == 0 or top_k <= 0:
            return []
        query = self._normalise(np.asarray([query_vector], dtype=np.float32))[0]
        with self._lock:
            scores = self._matrix @ query
            ids = self._ids.copy()
        # lexsort sorts by the last key first: score descending, then id ascending.
        order = np.lexsort((ids, -scores))[:top_k]
        return [(int(ids[i]), float(scores[i])) for i in order]

    def check_compatible(self, model_version: str, dimension: int) -> None:
        """Refuse to serve vectors built by another model (stale index guard)."""
        if self.model_version != model_version or self.dimension != dimension:
            raise StaleIndexError(
                f"index built with {self.model_version} (dim {self.dimension}) but the "
                f"provider is {model_version} (dim {dimension}); rebuild the index"
            )

    def save(self, directory: Path) -> None:
        """Write vectors, ids and metadata to directory."""
        directory.mkdir(parents=True, exist_ok=True)
        with self._lock:
            np.save(directory / "vectors.npy", self._matrix)
            np.save(directory / "ids.npy", self._ids)
            meta = StoreMeta(
                self.model_version,
                self.model_name,
                self.dimension,
                len(self._ids),
                self.built_at,
                self.build_seconds,
            )
        (directory / "meta.json").write_text(json.dumps(meta.__dict__, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path) -> VectorStore:
        """Load a saved store. Raises FileNotFoundError if it was never built."""
        meta_path = directory / "meta.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"No vector index in {directory}. Run make index first.")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        store = cls(int(meta["dimension"]), meta["model_version"], meta.get("model_name", ""))
        store.built_at = meta.get("built_at", "")
        store.build_seconds = float(meta.get("build_seconds", 0.0))
        store._ids = np.load(directory / "ids.npy")
        store._matrix = np.load(directory / "vectors.npy")
        return store

    @staticmethod
    def size_on_disk(directory: Path) -> int:
        """Total bytes of the store files."""
        return sum(p.stat().st_size for p in directory.glob("*") if p.is_file())
