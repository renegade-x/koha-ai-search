"""Retrieval metrics and the paired bootstrap used by scripts/run_eval.py.

Formulas (binary relevance, cutoff k = 10):
  Recall@k   = |relevant ∩ top_k| / |relevant|          (queries with no relevant docs are skipped)
  DCG@k      = sum_{i=1..k} rel_i / log2(i + 1)
  IDCG@k     = sum_{i=1..min(k, |relevant|)} 1 / log2(i + 1)
  nDCG@k     = DCG@k / IDCG@k
  zero-result rate = share of queries with an empty result list
Paired bootstrap: resample query ids with replacement (seeded), recompute the mean
difference each time, report the 2.5 and 97.5 percentiles as a 95% interval.
"""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path


def load_qrels(path: Path) -> dict[str, set[int]]:
    """Read qrels.csv (query_id, biblionumber, relevance). relevance > 0 means relevant."""
    qrels: dict[str, set[int]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            qid = row["query_id"].strip()
            qrels.setdefault(qid, set())
            if int(row["relevance"]) > 0:
                qrels[qid].add(int(row["biblionumber"]))
    return qrels


def recall_at_k(ranked: list[int], relevant: set[int], k: int = 10) -> float | None:
    """Recall@k, or None when the query has no relevant records."""
    if not relevant:
        return None
    return len(set(ranked[:k]) & relevant) / len(relevant)


def ndcg_at_k(ranked: list[int], relevant: set[int], k: int = 10) -> float | None:
    """Binary-gain nDCG@k, or None when the query has no relevant records."""
    if not relevant:
        return None
    dcg = sum(1.0 / math.log2(i + 2) for i, doc in enumerate(ranked[:k]) if doc in relevant)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return dcg / ideal


def mean(values: list[float]) -> float | None:
    """Mean of the non-empty list, else None."""
    return sum(values) / len(values) if values else None


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile, pct in 0..100."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def paired_bootstrap(diffs: list[float], seed: int, resamples: int = 10000) -> dict:
    """95% bootstrap interval of the mean of paired per-query differences."""
    if not diffs:
        return {"n": 0, "mean_diff": None, "ci95_low": None, "ci95_high": None}
    rng = random.Random(seed)  # noqa: S311 - seeded resampling for statistics, not security
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))
    return {
        "n": n,
        "mean_diff": sum(diffs) / n,
        "ci95_low": means[int(0.025 * resamples)],
        "ci95_high": means[min(resamples - 1, int(0.975 * resamples))],
        "resamples": resamples,
        "seed": seed,
    }
