"""Group I: evaluation harness (TC-38, TC-39) plus metric unit tests.

These use ONLY the synthetic test fixtures (tiny catalog, queries_TEST_ONLY.csv and
synthetic_qrels_TEST_ONLY.csv). Nothing here is a reported result.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import pytest

from kohasearch.evaluation.harness import REFUSED
from kohasearch.evaluation.metrics import load_qrels, ndcg_at_k, paired_bootstrap, recall_at_k

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
QUERIES = FIXTURES / "queries_TEST_ONLY.csv"
QRELS = FIXTURES / "synthetic_qrels_TEST_ONLY.csv"


def _evaluate(services, catalog, out, qrels=QRELS):
    from run_eval import evaluate

    return evaluate(services, catalog, QUERIES, qrels, "test", 42, out)


@pytest.mark.ut
def test_metric_formulas_on_synthetic_fixture():
    qrels = load_qrels(QRELS)
    assert qrels["T04"] == {10}  # relevance 0 rows are not relevant
    assert recall_at_k([1, 5, 12], {1, 12, 2}) == pytest.approx(2 / 3)
    assert recall_at_k([1], set()) is None
    expected = (1 + 1 / math.log2(4)) / (1 + 1 / math.log2(3) + 1 / math.log2(4))
    assert ndcg_at_k([1, 5, 12], {1, 12, 2}) == pytest.approx(expected)
    assert ndcg_at_k([9, 9], {1}) == 0.0
    boot = paired_bootstrap([0.1, 0.1, 0.1], seed=1, resamples=200)
    assert boot["mean_diff"] == pytest.approx(0.1) and boot["ci95_low"] == pytest.approx(0.1)


@pytest.mark.it
@pytest.mark.eval
def test_tc_38_baseline_and_ai_run_on_the_same_test_set(services_factory, tiny_catalog, tmp_path):
    services = services_factory(tiny_catalog)
    metrics = _evaluate(services, tiny_catalog, tmp_path / "run")
    for method in ("A", "B", "C", "D", "D_raw"):
        q = metrics["quality"][method]
        assert q["queries"] == 4
        assert isinstance(q["recall_at_10"], float) and isinstance(q["ndcg_at_10"], float)
        assert q["unauthorized_results"] == 0
    with (tmp_path / "run" / "per_query.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert {(r["query_id"], r["method"]) for r in rows} == {
        (q, m) for q in ("T01", "T02", "T03", "T04") for m in ("A", "B", "C", "D", "D_raw")
    }
    for name in ("metrics.json", "per_query.csv", "errors_sample.csv"):
        assert (tmp_path / "run" / name).exists()
    assert "D_minus_A_recall" in metrics["paired_differences"]


@pytest.mark.it
@pytest.mark.eval
def test_tc_38b_relevance_metrics_refused_without_qrels(services_factory, tiny_catalog, tmp_path):
    services = services_factory(tiny_catalog)
    metrics = _evaluate(
        services, tiny_catalog, tmp_path / "nolabels", qrels=tmp_path / "missing.csv"
    )
    assert metrics["relevance_metrics_status"] == REFUSED
    assert metrics["quality"]["D"]["recall_at_10"] == REFUSED
    assert isinstance(metrics["quality"]["D"]["zero_result_rate"], float)  # still measured
    assert metrics["latency"]["A"]["p95_ms"] is not None


@pytest.mark.it
@pytest.mark.eval
def test_tc_39_evaluation_is_reproducible(services_factory, tiny_catalog, tmp_path):
    def deterministic(metrics: dict) -> str:
        keep = {k: v for k, v in metrics.items() if k not in ("latency",)}
        return json.dumps(keep, sort_keys=True, default=str)

    first = _evaluate(services_factory(tiny_catalog), tiny_catalog, tmp_path / "r1")
    second = _evaluate(services_factory(tiny_catalog), tiny_catalog, tmp_path / "r2")
    assert deterministic(first) == deterministic(second)  # latency is excluded: it is a timing

    def lists(path):
        with (path / "per_query.csv").open(encoding="utf-8") as handle:
            return [(r["query_id"], r["method"], r["top10_ids"]) for r in csv.DictReader(handle)]

    assert lists(tmp_path / "r1") == lists(tmp_path / "r2")
