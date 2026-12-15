"""Evaluation harness entry point.

    python scripts/run_eval.py --split dev --seed 42
    python scripts/run_eval.py --split test --seed 42 --out results/test_run1/

Runs A (default lexical), B (tuned lexical), C (dense only) and D (hybrid) on the same
queries, catalog and index. Relevance metrics (Recall@10, nDCG@10, paired bootstrap) are
computed ONLY when data/eval/qrels.csv exists; otherwise they are refused and labelled so.
Saves metrics.json, per_query.csv, config_snapshot.yaml and errors_sample.csv.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kohasearch.ai.vector_store import VectorStore  # noqa: E402
from kohasearch.evaluation.harness import (  # noqa: E402
    compute_metrics,
    load_queries,
    run_methods,
    write_errors_sample,
    write_per_query,
)
from kohasearch.evaluation.metrics import load_qrels  # noqa: E402


def sha256(path: Path) -> str | None:
    """File hash or None if the file does not exist."""
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit() -> str:
    """Current commit hash, or a note when there is none."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,  # noqa: S607
            cwd=ROOT,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "no git commit available"


def versions() -> dict[str, str]:
    """Installed versions of the libraries that affect results."""
    names = ["torch", "sentence-transformers", "transformers", "numpy", "Flask", "PyYAML"]
    found = {}
    for name in names:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "not installed"
    return found


def rss_mb() -> float:
    """Resident memory of this process in MB."""
    return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)


def evaluate(
    services,
    catalog_path: Path,
    queries_path: Path,
    qrels_path: Path | None,
    split: str,
    seed: int,
    out_dir: Path,
    k: int = 10,
    extra: dict | None = None,
) -> dict:
    """Run the evaluation with ready-made services and write every output file."""
    random.seed(seed)
    queries = load_queries(queries_path, split)
    if not queries:
        raise SystemExit(f"No queries for split '{split}' in {queries_path}")
    qrels = load_qrels(qrels_path) if qrels_path is not None and qrels_path.exists() else None
    runs = run_methods(services.adapter, catalog_path, queries, k)
    metrics = compute_metrics(runs, qrels, k, seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_per_query(runs, out_dir / "per_query.csv")
    metrics["errors_sample_rows"] = write_errors_sample(runs, out_dir / "errors_sample.csv")
    metrics["split"] = split
    metrics["seed"] = seed
    metrics["queries_file_sha256"] = sha256(queries_path)
    metrics["qrels_file_sha256"] = sha256(qrels_path) if qrels_path else None
    metrics.update(extra or {})
    (out_dir / "metrics.json").write_text(
        json.dumps(metrics, indent=2, default=str), encoding="utf-8"
    )
    return metrics


def main() -> int:
    """Command-line entry point."""
    from kohasearch.app_factory import build_services
    from kohasearch.config import load_dotenv_file, load_settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--queries", type=Path, default=ROOT / "data" / "eval" / "queries.csv")
    parser.add_argument("--qrels", type=Path, default=ROOT / "data" / "eval" / "qrels.csv")
    args = parser.parse_args()

    load_dotenv_file()
    settings = load_settings()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = args.out or ROOT / "results" / f"{stamp}_{args.split}"
    rss_before = rss_mb()
    services = build_services(settings)
    cold_start = services.adapter.warm_up()
    rss_after = rss_mb()
    vector_dir = settings.path("paths.vector_dir")
    store: VectorStore | None = services.store
    resources = {
        "rss_mb_before_model_load": rss_before,
        "rss_mb_after_model_load": rss_after,
        "cold_start_ms": cold_start,
        "index_size_bytes": VectorStore.size_on_disk(vector_dir) if vector_dir.exists() else None,
        "index_build_seconds": store.build_seconds if store else None,
        "index_built_at": store.built_at if store else None,
        "api_cost": "0 (local model, no paid API)",
    }
    if not args.qrels.exists():
        print(
            "NOTE: data/eval/qrels.csv not found. Recall@10 and nDCG@10 are REFUSED until human "
            "labels exist. Latency, zero-result rate, fallback rate and unauthorized count are "
            "still measured."
        )
    catalog_path = settings.path("paths.catalog_db")
    metrics = evaluate(
        services,
        catalog_path,
        args.queries,
        args.qrels,
        args.split,
        args.seed,
        out_dir,
        args.k,
        {"resources": resources},
    )
    snapshot = {
        "created_at_utc": stamp,
        "split": args.split,
        "seed": args.seed,
        "git_commit": git_commit(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "library_versions": versions(),
        "model": {
            "provider": settings.get("ai.provider"),
            "name": settings.get("ai.model_name"),
            "revision": settings.get("ai.model_revision"),
            "index_model_version": store.model_version if store else None,
        },
        "catalog_sha256": sha256(catalog_path),
        "settings": settings.raw,
    }
    (out_dir / "config_snapshot.yaml").write_text(
        yaml.safe_dump(snapshot, sort_keys=False), encoding="utf-8"
    )
    services.adapter.close()
    print(f"wrote {out_dir}")
    print(
        json.dumps(
            {m: {k: v for k, v in q.items()} for m, q in metrics["quality"].items()}, indent=2
        )
    )
    print(json.dumps(metrics["latency"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
