"""Build (or rebuild) the semantic index with the provider named in the config.

    python scripts/build_index.py                     # provider from config/default.yaml
    python scripts/build_index.py --provider sbert_alt

Writes data/processed/vectors/ (numpy store) and CatalogVector + ModelRegistry rows in
data/processed/sidecar.sqlite. Prints counts and measured timings (cold start, build time,
RSS memory). Switching provider always needs a rebuild: the search refuses a stale index.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kohasearch.ai.providers import create_provider  # noqa: E402
from kohasearch.ai.vector_store import VectorStore  # noqa: E402
from kohasearch.app_factory import build_indexer  # noqa: E402
from kohasearch.catalog.db import connect  # noqa: E402
from kohasearch.catalog.repositories import CatalogRepository  # noqa: E402
from kohasearch.config import load_dotenv_file, load_settings  # noqa: E402
from kohasearch.sidecar.repositories import SidecarRepository, connect_sidecar  # noqa: E402


def rss_mb() -> float:
    """Resident memory of this process in MB."""
    return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)


def main() -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default=None, help="override ai.provider")
    args = parser.parse_args()
    load_dotenv_file()
    overrides = {"ai": {"provider": args.provider}} if args.provider else None
    settings = load_settings(overrides=overrides)
    catalog = CatalogRepository(connect(settings.path("paths.catalog_db")))
    sidecar = SidecarRepository(connect_sidecar(settings.path("paths.sidecar_db")))
    rss_before = rss_mb()
    provider = create_provider(settings)
    start = time.perf_counter()
    cold_ms = provider.warm_up()
    print(
        f"provider={settings.get('ai.provider')} cold start {cold_ms:.0f} ms "
        f"(includes model load, measured {time.perf_counter() - start:.1f} s)"
    )
    _, report = build_indexer(settings, catalog, provider, sidecar).rebuild()
    vector_dir = settings.path("paths.vector_dir")
    summary = {
        "provider": settings.get("ai.provider"),
        "model_version": report.model_version,
        "indexed": report.indexed,
        "skipped_short_text": report.skipped_short,
        "build_seconds": report.seconds,
        "cold_start_ms": round(cold_ms, 1),
        "rss_mb_before_model": rss_before,
        "rss_mb_after_build": rss_mb(),
        "index_size_bytes": VectorStore.size_on_disk(vector_dir),
        "catalog_records": catalog.count_biblios(),
    }
    print(json.dumps(summary, indent=2))
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / f"index_build_{summary['provider']}.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
