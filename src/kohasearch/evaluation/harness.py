"""Evaluation harness: runs methods A, B, C, D on the same queries and computes metrics.

Ranked list evaluated per method:
  A, B   lexical ranking after the visibility rules
  C      dense-only ranking after the visibility rules (no uncertainty display rule)
  D      what the patron sees: hybrid ranking after visibility AND the uncertainty rule
  D_raw  hybrid ranking after visibility, before the uncertainty rule (diagnostic)
Relevance metrics are computed only when qrels (human labels) are given; otherwise they are
refused. Latency, zero-result rate, fallback rate and unauthorized-result count need no labels.
"""

from __future__ import annotations

import csv
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path

from kohasearch.evaluation.metrics import mean, ndcg_at_k, paired_bootstrap, percentile, recall_at_k

METHODS = ("A", "B", "C", "D")
REFUSED = "REFUSED: data/eval/qrels.csv not found. Relevance metrics need human labels."


@dataclass
class QueryRun:
    """One method on one query."""

    query_id: str
    group: str
    method: str
    ranked: list[int]
    latency_ms: float
    fallback_reason: str | None
    unauthorized: int
    recall: float | None = None
    ndcg: float | None = None


@dataclass
class EvalOutput:
    """Everything run_eval.py writes."""

    runs: list[QueryRun] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


def load_queries(path: Path, split: str) -> list[dict]:
    """Rows of queries.csv for the split ('all' = every row)."""
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [r for r in rows if split == "all" or r["split"] == split]


def unauthorized_ids(catalog_path: Path, ids: list[int], branch: str | None = None) -> int:
    """Independent visibility check written with plain SQL (not VisibilityValidator), so a bug
    in the validator cannot hide itself: count ids that are suppressed, missing or have no
    non-withdrawn item (at the branch, if given)."""
    if not ids:
        return 0
    conn = sqlite3.connect(f"file:{catalog_path.as_posix()}?mode=ro", uri=True)
    bad = 0
    for biblionumber in ids:
        row = conn.execute(
            "SELECT opac_suppressed FROM biblio WHERE biblionumber = ?", (biblionumber,)
        ).fetchone()
        sql = "SELECT count(*) FROM items WHERE biblionumber = ? AND withdrawn = 0"
        params: tuple = (biblionumber,)
        if branch:
            sql += " AND homebranch = ?"
            params = (biblionumber, branch)
        live = conn.execute(sql, params).fetchone()[0]
        if row is None or row[0] == 1 or live == 0:
            bad += 1
    conn.close()
    return bad


def run_methods(adapter, catalog_path: Path, queries: list[dict], k: int = 10) -> list[QueryRun]:
    """Run every method on every query (same catalog, same index, same order)."""
    runs: list[QueryRun] = []
    for query in queries:
        for method in METHODS:
            start = time.perf_counter()
            result = adapter.search({"query": query["query_text"], "method": method})
            latency = (time.perf_counter() - start) * 1000
            lists = {method: result.shown_ids if method == "D" else result.ranked_ids}
            if method == "D":
                lists["D_raw"] = result.ranked_ids
            for name, ranked in lists.items():
                runs.append(
                    QueryRun(
                        query_id=query["query_id"],
                        group=query["group"],
                        method=name,
                        ranked=ranked[:k],
                        latency_ms=round(latency, 3),
                        fallback_reason=result.fallback_reason,
                        unauthorized=unauthorized_ids(catalog_path, ranked[:k]),
                    )
                )
    return runs


def compute_metrics(
    runs: list[QueryRun], qrels: dict[str, set[int]] | None, k: int, seed: int
) -> dict:
    """Aggregate per method and per group. Relevance metrics only when qrels is given."""
    methods = sorted({r.method for r in runs})
    groups = sorted({r.group for r in runs})
    if qrels is not None:
        for run in runs:
            relevant = qrels.get(run.query_id, set())
            run.recall = recall_at_k(run.ranked, relevant, k)
            run.ndcg = ndcg_at_k(run.ranked, relevant, k)

    def summarise(selected: list[QueryRun]) -> dict:
        out = {
            "queries": len(selected),
            "zero_result_rate": mean([1.0 if not r.ranked else 0.0 for r in selected]),
            "unauthorized_results": sum(r.unauthorized for r in selected),
            "fallback_rate": mean([1.0 if r.fallback_reason else 0.0 for r in selected]),
        }
        if qrels is None:
            out["recall_at_10"] = REFUSED
            out["ndcg_at_10"] = REFUSED
        else:
            judged = [r for r in selected if r.recall is not None]
            out["judged_queries"] = len(judged)
            out["recall_at_10"] = mean([r.recall for r in judged])
            out["ndcg_at_10"] = mean([r.ndcg for r in judged])
        return out

    quality = {m: summarise([r for r in runs if r.method == m]) for m in methods}
    by_group = {
        g: {m: summarise([r for r in runs if r.method == m and r.group == g]) for m in methods}
        for g in groups
    }
    latency = {}
    for m in methods:
        values = [r.latency_ms for r in runs if r.method == m]
        latency[m] = {
            "p50_ms": percentile(values, 50),
            "p95_ms": percentile(values, 95),
            "max_ms": max(values) if values else None,
            "n": len(values),
        }
    paired: dict = {}
    if qrels is not None and "D" in methods:
        for baseline in [m for m in methods if m not in ("D", "D_raw")]:
            for metric in ("recall", "ndcg"):
                diffs = []
                for d_run in [r for r in runs if r.method == "D"]:
                    base = next(
                        r for r in runs if r.method == baseline and r.query_id == d_run.query_id
                    )
                    if getattr(d_run, metric) is not None and getattr(base, metric) is not None:
                        diffs.append(getattr(d_run, metric) - getattr(base, metric))
                paired[f"D_minus_{baseline}_{metric}"] = paired_bootstrap(diffs, seed)
    return {
        "k": k,
        "relevance_metrics_status": "computed from qrels" if qrels is not None else REFUSED,
        "quality": quality,
        "by_group": by_group,
        "paired_differences": paired or "not computed (no qrels)",
        "latency": latency,
    }


def write_per_query(runs: list[QueryRun], path: Path) -> None:
    """per_query.csv: one row per (query, method)."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "query_id",
                "group",
                "method",
                "n_results",
                "top10_ids",
                "recall_at_10",
                "ndcg_at_10",
                "latency_ms",
                "fallback_reason",
                "unauthorized",
            ]
        )
        for r in runs:
            writer.writerow(
                [
                    r.query_id,
                    r.group,
                    r.method,
                    len(r.ranked),
                    " ".join(map(str, r.ranked)),
                    "" if r.recall is None else round(r.recall, 6),
                    "" if r.ndcg is None else round(r.ndcg, 6),
                    r.latency_ms,
                    r.fallback_reason or "",
                    r.unauthorized,
                ]
            )


def write_errors_sample(runs: list[QueryRun], path: Path) -> int:
    """Queries where D returns nothing, or (with labels) D is worse than a baseline."""
    rows = []
    by_key = {(r.query_id, r.method): r for r in runs}
    for d_run in [r for r in runs if r.method == "D"]:
        if not d_run.ranked:
            rows.append([d_run.query_id, d_run.group, "D returned nothing", "", "", ""])
        for baseline in ("A", "B", "C"):
            base = by_key.get((d_run.query_id, baseline))
            if (
                base
                and d_run.recall is not None
                and base.recall is not None
                and d_run.recall < base.recall
            ):
                rows.append(
                    [
                        d_run.query_id,
                        d_run.group,
                        f"D recall below {baseline}",
                        round(d_run.recall, 4),
                        round(base.recall, 4),
                        " ".join(map(str, base.ranked)),
                    ]
                )
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["query_id", "group", "issue", "d_recall", "baseline_recall", "baseline_top10"]
        )
        writer.writerows(rows)
    return len(rows)
