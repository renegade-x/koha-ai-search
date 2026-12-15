"""Shared pytest fixtures.

Two catalogs are used:
  * tiny_catalog: 12 hand-written SYNTHETIC records with known text, for tests that need an
    exact expected output. Written for tests only; not Open Library data.
  * mini_catalog: tests/fixtures/mini_catalog.sqlite, a 200-record sample of the real built
    catalog (Open Library text + synthetic holdings), including all test-marker records.
All tests use FakeEmbeddingProvider unless marked real_model.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

from kohasearch.ai.provider import EmbeddingProvider
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.vector_store import VectorStore
from kohasearch.app_factory import Services, build_indexer, build_services
from kohasearch.catalog.db import connect, create_schema, rebuild_fts
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.config import Settings, load_settings
from kohasearch.sidecar.repositories import SidecarRepository, connect_sidecar

FIXTURES = Path(__file__).parent / "fixtures"

# Test-only secret values (not real secrets; set for every test session).
TEST_ENV = {
    "QUERY_HASH_SALT": "test-salt-not-a-secret",
    "FLASK_SECRET_KEY": "test-flask-key-not-a-secret",  # pragma: allowlist secret
    "REVIEWER_TOKEN": "test-reviewer-token",
    "AI_API_KEY": "",
}

# (biblionumber, title, author, subjects, summary, suppressed,
#  items[(branch, itype, withdrawn)], private_note)
TINY_RECORDS = [
    (
        1,
        "Safe drinking water for cities",
        "Ada Rivers",
        "Water supply; Urban health",
        "How cities treat and deliver clean water to residents.",
        0,
        [("MAIN", "BK", 0)],
        None,
    ),
    (
        2,
        "Urban water treatment engineering",
        "Ben Pipe",
        "Water treatment plants; Engineering",
        "Design of plants that purify municipal water supplies.",
        0,
        [("NORTH", "BK", 0)],
        None,
    ),
    (
        3,
        "The history of Rome",
        "Cato Stone",
        "Rome; History",
        "Rise and fall of the Roman empire.",
        0,
        [("MAIN", "BK", 0), ("SOUTH", "BK", 0)],
        None,
    ),
    (
        4,
        "Cooking with vegetables",
        "Dana Leaf",
        "Cooking; Vegetables",
        "Simple vegetable recipes for every season.",
        0,
        [("SOUTH", "BK", 0)],
        None,
    ),
    (
        5,
        "Learning Python programming",
        "Eli Code",
        "Python (Computer program language); Programming",
        "An introduction to programming using the Python language.",
        0,
        [("SCI", "BK", 0)],
        None,
    ),
    (
        6,
        "Hidden water secrets",
        "Fay Hide",
        "Water supply",
        "A suppressed record about water.",
        1,
        [("MAIN", "BK", 0)],
        None,
    ),
    (
        7,
        "Withdrawn water handbook",
        "Gus Gone",
        "Water supply",
        "Every copy has been withdrawn.",
        0,
        [("MAIN", "BK", 1), ("NORTH", "BK", 1)],
        None,
    ),
    (
        8,
        "Science library water atlas",
        "Hal Map",
        "Water supply; Maps",
        "Only held at the science library.",
        0,
        [("SCI", "REF", 0)],
        None,
    ),
    (
        9,
        "Private note test record about rivers",
        "Ivy Note",
        "Rivers",
        "A record that carries a synthetic private note.",
        0,
        [("MAIN", "BK", 0)],
        "PATRON-NOTE-DO-NOT-INDEX synthetic test value",
    ),
    (
        10,
        "Gardening for children",
        "Jo Green",
        "Gardening; Juvenile literature",
        "Growing plants with kids at home.",
        0,
        [("NORTH", "BK", 0)],
        None,
    ),
    (11, "Short", "Kit Brief", None, None, 0, [("MAIN", "BK", 0)], None),
    (
        12,
        "Clean water and public health",
        "Lee Well",
        "Water; Public health",
        "Why clean drinking water prevents disease in towns.",
        0,
        [("MAIN", "BK", 0)],
        None,
    ),
]


@pytest.fixture(autouse=True)
def _test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in TEST_ENV.items():
        monkeypatch.setenv(key, value)


def write_tiny_catalog(path: Path) -> Path:
    """Create the 12-record synthetic catalog at path."""
    conn = sqlite3.connect(path)
    create_schema(conn)
    conn.executemany(
        "INSERT INTO branches VALUES (?, ?)",
        [("MAIN", "Main"), ("NORTH", "North"), ("SOUTH", "South"), ("SCI", "Science")],
    )
    item = 1
    for bib, title, author, subjects, summary, suppressed, items, note in TINY_RECORDS:
        conn.execute(
            "INSERT INTO biblio(biblionumber, title, author, subjects, summary, opac_suppressed, "
            "private_note) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (bib, title, author, subjects, summary, suppressed, note),
        )
        conn.execute("INSERT INTO biblio_metadata VALUES (?, ?, 'json-sim', '{}')", (bib, bib))
        for branch, itype, withdrawn in items:
            conn.execute(
                "INSERT INTO items VALUES (?, ?, ?, ?, ?, 0, ?)",
                (item, bib, f"TEST{item:06d}", branch, itype, withdrawn),
            )
            item += 1
    conn.commit()
    rebuild_fts(conn)
    conn.close()
    return path


@pytest.fixture
def tiny_catalog(tmp_path: Path) -> Path:
    """Path to a fresh copy of the tiny synthetic catalog."""
    return write_tiny_catalog(tmp_path / "tiny_catalog.sqlite")


@pytest.fixture
def mini_catalog(tmp_path: Path) -> Path:
    """Path to a fresh copy of the 200-record real-data sample."""
    source = FIXTURES / "mini_catalog.sqlite"
    if not source.exists():
        pytest.skip("tests/fixtures/mini_catalog.sqlite not built yet (run make data)")
    target = tmp_path / "mini_catalog.sqlite"
    shutil.copy(source, target)
    return target


@pytest.fixture
def mini_markers() -> dict:
    """Test marker ids of the mini catalog."""
    return json.loads((FIXTURES / "mini_test_markers.json").read_text(encoding="utf-8"))


def make_settings(tmp_path: Path, catalog_path: Path, overrides: dict | None = None) -> Settings:
    """Default settings with every path pointing into tmp_path and the fake provider."""
    base = {
        "ai": {"provider": "fake"},
        "paths": {
            "catalog_db": str(catalog_path),
            "sidecar_db": str(tmp_path / "sidecar.sqlite"),
            "vector_dir": str(tmp_path / "vectors"),
            "audit_log": str(tmp_path / "logs" / "audit.jsonl"),
            "app_log": str(tmp_path / "logs" / "app.log"),
        },
    }
    settings = load_settings(overrides=base)
    return settings.with_overrides(overrides or {})


def build_index(settings: Settings, provider: EmbeddingProvider) -> VectorStore:
    """Build the vector index for the catalog in settings with the given provider."""
    catalog = CatalogRepository(connect(settings.path("paths.catalog_db")))
    sidecar = SidecarRepository(connect_sidecar(settings.path("paths.sidecar_db")))
    store, _ = build_indexer(settings, catalog, provider, sidecar).rebuild()
    return store


ServicesFactory = Callable[..., Services]


@pytest.fixture
def services_factory(tmp_path: Path) -> ServicesFactory:
    """Factory: services_factory(catalog_path, provider=None, overrides=None, index=True)."""
    created: list[Services] = []

    def factory(
        catalog_path: Path,
        provider: EmbeddingProvider | None = None,
        overrides: dict | None = None,
        index: bool = True,
        index_provider: EmbeddingProvider | None = None,
    ) -> Services:
        settings = make_settings(tmp_path, catalog_path, overrides)
        provider = provider or FakeEmbeddingProvider(
            dimension=int(settings.get("ai.fake_dimension"))
        )
        store = None
        if index:
            store = build_index(
                settings,
                index_provider
                or FakeEmbeddingProvider(
                    dimension=provider.info().dimension, version=provider.info().version
                ),
            )
        services = build_services(settings, provider=provider, store=store, use_saved_store=False)
        created.append(services)
        return services

    yield factory
    for services in created:
        services.adapter.close()


def read_audit(services: Services) -> list[dict]:
    """All audit events written by these services."""
    return services.audit.read_all()


def env_secret_values() -> list[str]:
    """Current values of the secret env vars (non-empty)."""
    return [os.environ[k] for k in TEST_ENV if os.environ.get(k)]
