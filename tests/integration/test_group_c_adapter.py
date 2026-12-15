"""Group C: AI component and adapter (TC-09 to TC-14)."""

from __future__ import annotations

import time

import pytest

from helpers import FIXED_QUERY, FIXED_RECORD, fixed_similarity_setup
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.vector_store import VectorStore
from kohasearch.app_factory import build_services

HIGH = 0.55
LOW = 0.35


@pytest.mark.ut
def test_tc_09_adapter_returns_standard_result_object(services_factory, tiny_catalog):
    services = services_factory(tiny_catalog)
    result = services.adapter.search({"query": "clean drinking water", "method": "D"})
    assert result.run_id and result.method == "D"
    assert result.model_version == "fake-v1"
    for key in (
        "validate_ms",
        "lexical_ms",
        "semantic_ms",
        "fusion_ms",
        "visibility_ms",
        "total_ms",
    ):
        assert isinstance(result.latency_ms[key], float)
    assert result.items
    for item in result.items:  # prediction + confidence fields
        assert item.biblionumber > 0 and item.title and item.label
        assert item.source in ("lexical", "semantic", "both")
        if item.source != "lexical":
            assert isinstance(item.similarity, float) and item.band in ("high", "medium", "low")


@pytest.mark.it
def test_tc_10_provider_can_be_swapped_by_configuration_only(tmp_path, tiny_catalog, monkeypatch):
    from conftest import build_index, make_settings

    monkeypatch.setenv("AI_API_KEY", "stub-valid-local-test")  # pragma: allowlist secret
    settings_a = make_settings(tmp_path, tiny_catalog, {"ai": {"provider": "fake"}})
    build_index(settings_a, FakeEmbeddingProvider(dimension=64))
    services_a = build_services(settings_a)  # provider created from config
    result_a = services_a.adapter.search({"query": "clean water", "method": "D"})
    assert result_a.model_version == "fake-v1" and not result_a.fallback_used

    # Change ONLY the config value. The saved index was built by the old model: refused.
    settings_b = settings_a.with_overrides({"ai": {"provider": "remote_stub"}})
    services_b = build_services(settings_b)
    stale = services_b.adapter.search({"query": "clean water", "method": "D"})
    assert stale.fallback_used and stale.fallback_reason == "stale_index"

    # Rebuild the index with the configured provider and search again.
    build_index(settings_b, services_b.provider)
    services_b2 = build_services(settings_b)
    result_b = services_b2.adapter.search({"query": "clean water", "method": "D"})
    assert not result_b.fallback_used and result_b.model_version == "remote-stub-v1"
    versions = [e["model_version"] for e in services_b2.audit.read_all() if e["event"] == "search"]
    assert "fake-v1" in versions and "remote-stub-v1" in versions
    for services in (services_a, services_b, services_b2):
        services.adapter.close()


@pytest.mark.ut
@pytest.mark.parametrize(
    "kind", ["empty", "not_a_list", "nan", "wrong_dimension", "strings", "wrong_count"]
)
def test_tc_11_malformed_model_response_is_handled(services_factory, tiny_catalog, kind):
    provider = FakeEmbeddingProvider(mode="malformed", malformed_kind=kind)
    services = services_factory(tiny_catalog, provider=provider)
    result = services.adapter.search({"query": "clean water", "method": "D"})
    assert result.fallback_used and result.fallback_reason == "malformed_response"
    assert result.items and all(i.label == "Exact match" for i in result.items)
    assert services.audit.read_all()[-1]["fallback_reason"] == "malformed_response"


@pytest.mark.it
def test_tc_12_high_confidence_result_is_accepted_automatically(services_factory, tiny_catalog):
    services, _ = fixed_similarity_setup(services_factory, tiny_catalog, HIGH + 0.05)
    result = services.adapter.search({"query": FIXED_QUERY, "method": "D"})
    assert [i.biblionumber for i in result.items] == [FIXED_RECORD]
    assert result.items[0].label == "AI related (tentative)" and result.items[0].band == "high"
    assert result.pending_review == 0
    stored = services.sidecar.get_candidates(result.run_id)
    assert stored[0]["uncertainty_band"] == "high"
    assert services.review.list_pending() == []  # no human review needed


@pytest.mark.it
def test_tc_13_low_confidence_result_goes_to_human_review(services_factory, tiny_catalog):
    services, _ = fixed_similarity_setup(services_factory, tiny_catalog, HIGH - 0.05)
    result = services.adapter.search({"query": FIXED_QUERY, "method": "D"})
    assert result.items == []  # not applied automatically
    assert result.pending_review == 1
    pending = services.review.list_pending()
    assert [p["biblionumber"] for p in pending] == [FIXED_RECORD]
    assert pending[0]["uncertainty_band"] == "medium"


@pytest.mark.it
def test_tc_14_timeout_triggers_the_fallback(services_factory, tiny_catalog):
    provider = FakeEmbeddingProvider(mode="slow", delay_ms=1500)
    services = services_factory(
        tiny_catalog, provider=provider, overrides={"ai": {"timeout_ms": 200}}
    )
    start = time.perf_counter()
    result = services.adapter.search({"query": "clean water", "method": "D"})
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert result.fallback_used and result.fallback_reason == "timeout"
    assert elapsed_ms < 1000  # cancelled at the budget, did not wait for the slow call
    assert result.items and all(i.label == "Exact match" for i in result.items)
    event = services.audit.read_all()[-1]
    assert event["fallback_reason"] == "timeout"
    assert event["latency_ms"]["semantic_ms"] >= 200


@pytest.mark.it
@pytest.mark.real_model
def test_tc_10b_real_provider_swap_sbert_local_to_sbert_alt(tmp_path, tiny_catalog):
    from conftest import build_index, make_settings
    from kohasearch.ai.providers import create_provider

    versions = []
    for name in ("sbert_local", "sbert_alt"):
        settings = make_settings(tmp_path, tiny_catalog, {"ai": {"provider": name}})
        provider = create_provider(settings)
        build_index(settings, provider)
        services = build_services(settings)
        services.adapter.warm_up()  # as the web app, CLI and scripts do before serving
        result = services.adapter.search({"query": "safe drinking water in cities", "method": "D"})
        assert not result.fallback_used
        versions.append(result.model_version)
        services.adapter.close()
    assert versions[0] != versions[1]
    assert VectorStore.load(tmp_path / "vectors").model_version == versions[1]
