"""Group F: AI-specific behaviour (TC-26 to TC-30).

TC-26 to TC-28 have two versions: one with the fake provider (always runs) and one with the
real sentence-transformers model (marked real_model). The real-model tests record measured
values with record_property so they appear in the JUnit XML report.
"""

from __future__ import annotations

import sqlite3

import pytest

from helpers import FIXED_QUERY, fixed_similarity_setup
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.catalog.db import create_schema, rebuild_fts
from kohasearch.rules.uncertainty import uncertainty_band
from kohasearch.rules.validation import ValidationError
from kohasearch.web.app import create_app

HIGH = 0.55
LOW = 0.35
REAL = {"ai": {"provider": "sbert_local", "timeout_ms": 5000}}


def jaccard(a: list[int], b: list[int]) -> float:
    """Overlap of two result sets (1.0 = same records)."""
    if not a and not b:
        return 1.0
    return len(set(a) & set(b)) / len(set(a) | set(b))


def real_services(services_factory, catalog):
    from kohasearch.ai.providers.sbert_local import SbertLocalProvider
    from kohasearch.config import load_settings

    settings = load_settings()
    provider = SbertLocalProvider(
        settings.get("ai.model_name"), settings.get("ai.model_revision"), 1
    )
    return services_factory(catalog, provider=provider, overrides=REAL, index_provider=provider)


def _consistency(services, record_property) -> int:
    outputs = set()
    for _ in range(10):
        result = services.adapter.search({"query": "safe drinking water in cities", "method": "D"})
        outputs.add(tuple((i.biblionumber, i.label, i.similarity) for i in result.items))
    record_property("distinct_outputs_of_10_runs", len(outputs))
    return len(outputs)


@pytest.mark.ai
def test_tc_26_consistency_across_repeated_runs(services_factory, tiny_catalog, record_property):
    assert _consistency(services_factory(tiny_catalog), record_property) == 1


@pytest.mark.ai
@pytest.mark.real_model
def test_tc_26b_consistency_real_model(services_factory, mini_catalog, record_property):
    # Allowed variation: identical output in all 10 runs (CPU inference, fixed threads).
    assert _consistency(real_services(services_factory, mini_catalog), record_property) == 1


def _sensitivity(services, record_property) -> dict[str, float]:
    def ids(q):
        return services.adapter.search({"query": q, "method": "D"}).ranked_ids[:10]

    base = ids("safe drinking water in cities")
    overlaps = {
        "spacing": jaccard(base, ids("  safe   drinking water  in cities ")),
        "case": jaccard(base, ids("Safe Drinking Water In Cities")),
        "typo": jaccard(base, ids("safe drinkng water in cities")),
        "word_order": jaccard(base, ids("in cities safe drinking water")),
    }
    for name, value in overlaps.items():
        record_property(f"jaccard_top10_{name}", round(value, 3))
    return overlaps


@pytest.mark.ai
def test_tc_27_sensitivity_to_small_input_changes(services_factory, tiny_catalog, record_property):
    overlaps = _sensitivity(services_factory(tiny_catalog), record_property)
    assert overlaps["spacing"] == 1.0 and overlaps["case"] == 1.0


@pytest.mark.ai
@pytest.mark.real_model
def test_tc_27b_sensitivity_real_model(services_factory, mini_catalog, record_property):
    overlaps = _sensitivity(real_services(services_factory, mini_catalog), record_property)
    assert overlaps["spacing"] == 1.0 and overlaps["case"] == 1.0  # normalised before the model
    # Acceptable range (a proposal, set before running): at least half the top-10 shared.
    assert overlaps["word_order"] >= 0.5
    assert overlaps["typo"] >= 0.5


BOUNDARY_QUERIES = [
    "a",
    "x" * 256,
    "zygomorphic orchid pollination in alpine meadows",
    "🙂 water ☔",
    "WATER!!! ??? ...",
    "the of and",
]


def _boundary(services) -> list[str]:
    statuses = []
    for query in BOUNDARY_QUERIES:
        result = services.adapter.search({"query": query, "method": "D"})
        assert result.status in ("ok", "empty", "fallback")
        for item in result.ai_items:  # any AI result carries a band, never a bare score
            assert item.band in ("high", "medium") and item.label.startswith("AI related")
        statuses.append(result.status)
    with pytest.raises(ValidationError):
        services.adapter.search({"query": "<<<>>>", "method": "D"})  # nothing left after cleaning
    return statuses


@pytest.mark.ai
def test_tc_28_boundary_and_rare_inputs(services_factory, tiny_catalog, record_property):
    record_property("statuses", ",".join(_boundary(services_factory(tiny_catalog))))


@pytest.mark.ai
@pytest.mark.real_model
def test_tc_28b_boundary_and_rare_inputs_real_model(
    services_factory, mini_catalog, record_property
):
    record_property("statuses", ",".join(_boundary(real_services(services_factory, mini_catalog))))


@pytest.mark.ai
def test_tc_29_confidence_exactly_at_threshold(services_factory, tiny_catalog):
    assert uncertainty_band(HIGH, HIGH, LOW) == "high"  # >= is accept
    assert uncertainty_band(LOW, HIGH, LOW) == "medium"
    assert uncertainty_band(LOW - 1e-6, HIGH, LOW) == "low"
    for similarity, expected_items, expected_pending in ((HIGH, 1, 0), (LOW, 0, 1)):
        outcomes = set()
        for _ in range(10):
            services, _ = fixed_similarity_setup(services_factory, tiny_catalog, similarity)
            result = services.adapter.search({"query": FIXED_QUERY, "method": "D"})
            outcomes.add(
                (len(result.items), result.pending_review, tuple(i.label for i in result.items))
            )
        assert len(outcomes) == 1  # same behaviour every time
        items, pending, _labels = next(iter(outcomes))
        assert (items, pending) == (expected_items, expected_pending)


@pytest.mark.ai
def test_tc_30_not_enough_data_for_the_ai_feature(services_factory, tiny_catalog, tmp_path):
    # (a) Empty vector index: standard method is used, no AI result is shown.
    services = services_factory(tiny_catalog, index=False)
    result = services.adapter.search({"query": "clean water", "method": "D"})
    assert result.fallback_reason == "index_empty" and not result.ai_items and result.items
    # (b) Empty catalog: the empty state is shown, with no meaningless prediction.
    empty = tmp_path / "empty.sqlite"
    conn = sqlite3.connect(empty)
    create_schema(conn)
    rebuild_fts(conn)
    conn.close()
    empty_services = services_factory(empty, index=True)
    html = create_app(empty_services).test_client().get("/results?q=water").data.decode()
    assert 'id="empty-state"' in html and "AI related (tentative)" not in html
    # (c) A new record with no vector yet: found lexically only, never as an AI guess.
    provider = FakeEmbeddingProvider()
    services_c = services_factory(tiny_catalog, provider=provider)
    services_c.adapter.store.delete(12)
    result_c = services_c.adapter.search({"query": "clean water", "method": "D"})
    item_12 = [i for i in result_c.items if i.biblionumber == 12]
    assert item_12 and item_12[0].source == "lexical" and item_12[0].similarity is None
