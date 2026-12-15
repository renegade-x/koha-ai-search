"""Composition root: builds every component from Settings.

This is the only module (besides ai/providers/__init__.py) that decides which concrete
provider is used. Business rules, search and web code receive ready-made objects.
"""

from __future__ import annotations

from dataclasses import dataclass

from kohasearch.ai.indexer import CatalogIndexer
from kohasearch.ai.provider import EmbeddingProvider
from kohasearch.ai.providers import create_provider
from kohasearch.ai.vector_store import VectorStore
from kohasearch.audit.search_audit import SearchAudit
from kohasearch.catalog.db import connect
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.config import Settings, get_secret
from kohasearch.review.queue import ReviewQueue
from kohasearch.rules.privacy import PrivacyGuard
from kohasearch.search.adapter import SearchAdapter
from kohasearch.search.lexical import LexicalSearcher, load_synonyms
from kohasearch.sidecar.repositories import SidecarRepository, connect_sidecar


@dataclass
class Services:
    """All long-lived objects of one running application."""

    settings: Settings
    catalog: CatalogRepository
    sidecar: SidecarRepository
    audit: SearchAudit
    guard: PrivacyGuard
    provider: EmbeddingProvider | None
    store: VectorStore | None
    adapter: SearchAdapter
    indexer: CatalogIndexer | None
    review: ReviewQueue


def build_indexer(
    settings: Settings,
    catalog: CatalogRepository,
    provider: EmbeddingProvider,
    sidecar: SidecarRepository,
) -> CatalogIndexer:
    """CatalogIndexer configured from settings."""
    return CatalogIndexer(
        catalog,
        provider,
        sidecar,
        settings.path("paths.vector_dir"),
        list(settings.get("indexer.allowlist_fields")),
        int(settings.get("indexer.min_text_chars")),
        int(settings.get("indexer.max_text_chars")),
        int(settings.get("ai.batch_size")),
    )


def load_store(settings: Settings) -> VectorStore | None:
    """The saved vector store, or None if it was never built."""
    try:
        return VectorStore.load(settings.path("paths.vector_dir"))
    except FileNotFoundError:
        return None


def build_services(
    settings: Settings,
    provider: EmbeddingProvider | None = None,
    store: VectorStore | None = None,
    use_saved_store: bool = True,
) -> Services:
    """Wire everything. provider/store arguments let tests inject fakes."""
    salt = get_secret("QUERY_HASH_SALT")
    catalog = CatalogRepository(connect(settings.path("paths.catalog_db"), read_only=True))
    sidecar = SidecarRepository(connect_sidecar(settings.path("paths.sidecar_db")))
    audit = SearchAudit(settings.path("paths.audit_log"))
    guard = PrivacyGuard(list(settings.get("privacy.sensitive_fields")))
    if provider is None and settings.get("ai.enabled"):
        provider = create_provider(settings)
    if store is None and use_saved_store:
        store = load_store(settings)
    lexical = LexicalSearcher(
        catalog,
        list(settings.get("search.lexical_fields")),
        load_synonyms(settings.path("search.synonyms_file")),
        int(settings.get("search.or_fallback_min_results")),
    )
    adapter = SearchAdapter(
        settings, catalog, lexical, sidecar, audit, guard, salt, provider, store
    )
    indexer = build_indexer(settings, catalog, provider, sidecar) if provider is not None else None

    def reindex(biblionumber: int) -> str:
        if indexer is None or adapter.store is None:
            return "not reindexed (AI disabled or no index)"
        return indexer.update(adapter.store, biblionumber)

    review = ReviewQueue(sidecar, catalog, reindex)
    return Services(
        settings, catalog, sidecar, audit, guard, provider, store, adapter, indexer, review
    )
