"""Small helpers shared by several test files (imported as `from helpers import ...`)."""

from __future__ import annotations

import math

from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.vector_store import VectorStore

FIXED_QUERY = "zzqq"  # matches nothing lexically in the tiny catalog
FIXED_RECORD = 4  # "Cooking with vegetables": visible, one item at SOUTH


def fixed_similarity_setup(services_factory, catalog_path, similarity: float, overrides=None):
    """Services where searching FIXED_QUERY gives exactly one semantic hit, FIXED_RECORD,
    with cosine similarity `similarity` (2-dimensional vectors, so the value is exact)."""
    query_vector = [similarity, math.sqrt(max(0.0, 1.0 - similarity * similarity))]
    provider = FakeEmbeddingProvider(
        dimension=2, version="fake-2d", fixed_vectors={FIXED_QUERY: query_vector}
    )
    services = services_factory(catalog_path, provider=provider, overrides=overrides, index=False)
    store = VectorStore(2, "fake-2d", "fake")
    store.replace_all([FIXED_RECORD], [[1.0, 0.0]])
    services.adapter.store = store
    return services, provider


class StubStore:
    """Vector store double that returns whatever hits a test wants (failure injection)."""

    def __init__(self, hits, model_version: str = "fake-v1", dimension: int = 64) -> None:
        self.hits = hits
        self.model_version = model_version
        self.dimension = dimension
        self.built_at = "test"

    def __len__(self) -> int:
        return max(1, len(self.hits))

    def check_compatible(self, model_version: str, dimension: int) -> None:
        return None

    def search(self, query_vector, top_k):
        return list(self.hits)[:top_k]
