"""Group B: deterministic business rules (TC-06 to TC-08)."""

from __future__ import annotations

import pytest

from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.vector_store import VectorStore
from kohasearch.catalog.db import connect
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.rules.visibility import VisibilityValidator
from kohasearch.search.rank_fusion import RankFusion


@pytest.mark.ut
def test_tc_06_rules_give_same_output_for_same_input(services_factory, tiny_catalog):
    validator = VisibilityValidator(CatalogRepository(connect(tiny_catalog)))
    fusion = RankFusion(60)
    services = services_factory(tiny_catalog)
    outputs = set()
    for _ in range(10):
        visibility = validator.filter([6, 1, 7, 8, 999, 1, 3], branch="MAIN")
        fused = fusion.fuse([1, 3, 12], [12, 2, 1, 9])
        result = services.adapter.search({"query": "clean water", "method": "D"})
        outputs.add(
            (
                tuple(visibility.visible_ids),
                tuple(sorted(visibility.dropped_reasons.items())),
                tuple((f.biblionumber, f.source) for f in fused),
                tuple(result.ranked_ids),
                tuple(i.label for i in result.items),
            )
        )
    assert len(outputs) == 1
    visible, reasons, *_ = next(iter(outputs))
    assert visible == (1, 3)
    assert dict(reasons) == {
        "branch_limit": 1,
        "no_available_item": 1,
        "not_found": 1,
        "opac_suppressed": 1,
    }


@pytest.mark.it
def test_tc_07_ai_output_breaking_rule_is_blocked(services_factory, tiny_catalog):
    provider = FakeEmbeddingProvider()
    services = services_factory(tiny_catalog, provider=provider, index=False)
    # Mock AI output: the vector store "recommends" a suppressed (6) and a withdrawn-only (7)
    # record, with vectors identical to the query so they rank first.
    query_vector = provider.embed(["water"])[0]
    store = VectorStore(64, "fake-v1", "fake")
    store.replace_all([6, 7, 1], [query_vector, query_vector, query_vector])
    services.adapter.store = store
    result = services.adapter.search({"query": "water", "method": "D"})
    shown = [item.biblionumber for item in result.items]
    assert 6 not in shown and 7 not in shown
    assert 6 not in result.ranked_ids and 7 not in result.ranked_ids
    assert "ai_output_blocked_by_rule" in result.flags
    assert result.dropped_reasons["opac_suppressed"] == 1
    assert result.dropped_reasons["no_available_item"] == 1
    assert 1 in shown  # the rule-approved result is still shown
    event = services.audit.read_all()[-1]
    assert event["dropped_reasons"]["opac_suppressed"] == 1
    assert "ai_output_blocked_by_rule" in event["flags"]


@pytest.mark.it
def test_tc_08_core_workflow_runs_without_the_ai_component(services_factory, tiny_catalog):
    provider = FakeEmbeddingProvider()
    services = services_factory(
        tiny_catalog, provider=provider, overrides={"ai": {"enabled": False}}
    )
    off = services.adapter.search({"query": "water supply", "method": "D"})
    baseline = services.adapter.search({"query": "water supply", "method": "A"})
    assert provider.call_count == 0
    assert off.fallback_used and off.fallback_reason == "ai_disabled"
    assert off.ranked_ids == baseline.ranked_ids  # same as the traditional method
    assert [i.biblionumber for i in off.items] == [i.biblionumber for i in baseline.items]
    assert all(i.label == "Exact match" for i in off.items)
    assert set(off.ranked_ids) == {1, 8}  # 6 suppressed and 7 withdrawn-only are hidden
