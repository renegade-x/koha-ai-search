"""Group E: failure injection (TC-20 to TC-25). Every fault is caused on purpose."""

from __future__ import annotations

import logging

import pytest

from helpers import StubStore
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.providers.remote_stub import RemoteStubProvider
from kohasearch.rules.privacy import PrivacyGuard
from kohasearch.rules.validation import ValidationError
from kohasearch.web.app import create_app


@pytest.mark.fi
def test_tc_20_model_unavailable_falls_back(services_factory, tiny_catalog):
    provider = FakeEmbeddingProvider(mode="unavailable")  # model service switched off
    services = services_factory(tiny_catalog, provider=provider)
    client = create_app(services).test_client()
    response = client.get("/results?q=clean+water")
    html = response.data.decode()
    assert response.status_code == 200
    assert 'id="fallback-notice"' in html and "not available" in html  # user sees a notice
    assert "Clean water and public health" in html  # normal results
    event = services.audit.read_all()[-1]
    assert event["fallback_used"] and event["fallback_reason"] == "provider_unavailable"
    # Remove the provider completely ("stop the service"): still usable.
    services.adapter.provider = None
    result = services.adapter.search({"query": "clean water", "method": "D"})
    assert result.fallback_reason == "provider_unavailable" and result.items
    # The system stays usable: when the model comes back, AI results return.
    services.adapter.provider = FakeEmbeddingProvider()
    recovered = services.adapter.search({"query": "clean water", "method": "D"})
    assert not recovered.fallback_used


@pytest.mark.fi
def test_tc_21_response_exceeds_allowed_latency(services_factory, tiny_catalog):
    provider = FakeEmbeddingProvider(mode="slow", delay_ms=1200)
    services = services_factory(
        tiny_catalog, provider=provider, overrides={"ai": {"timeout_ms": 300}}
    )
    result = services.adapter.search({"query": "rome history", "method": "D"})
    assert result.fallback_used and result.fallback_reason == "timeout"
    assert [i.biblionumber for i in result.items] == [3]
    event = services.audit.read_all()[-1]
    assert event["fallback_reason"] == "timeout"
    assert 300 <= event["latency_ms"]["semantic_ms"] < 1200  # the slow call is recorded


@pytest.mark.fi
@pytest.mark.parametrize(
    "partial",
    [
        {},
        {"method": "D"},
        {"query": None},
        {"query": ["water"]},
        {"query": "water", "page": "x"},
        "not-a-mapping",
    ],
)
def test_tc_22_incomplete_input_reaching_service_layer_is_rejected(
    services_factory, tiny_catalog, partial
):
    provider = FakeEmbeddingProvider()
    services = services_factory(tiny_catalog, provider=provider)
    with pytest.raises(ValidationError):
        services.adapter.search(partial)  # bypasses the web form check entirely
    assert provider.call_count == 0
    event = services.audit.read_all()[-1]
    assert event["event"] == "request_rejected" and event["provider_called"] is False


@pytest.mark.fi
@pytest.mark.parametrize(
    "hits,expected_reason",
    [
        ([(-5, 0.9)], "malformed_response"),  # impossible record id
        ([("abc", 0.9)], "malformed_response"),  # invalid category of id
        ([(1, 3.5)], "malformed_response"),  # impossible similarity
    ],
)
def test_tc_23_output_violating_rule_is_blocked(
    services_factory, tiny_catalog, hits, expected_reason
):
    services = services_factory(tiny_catalog, index=False)
    services.adapter.store = StubStore(hits)
    result = services.adapter.search({"query": "clean water", "method": "D"})
    assert result.fallback_used and result.fallback_reason == expected_reason
    assert all(i.label == "Exact match" for i in result.items)


@pytest.mark.fi
def test_tc_23b_suppressed_or_unknown_id_from_ai_is_blocked_and_flagged(
    services_factory, tiny_catalog
):
    services = services_factory(
        tiny_catalog, index=False, overrides={"uncertainty": {"sim_threshold_high": 0.5}}
    )
    services.adapter.store = StubStore([(6, 0.95), (999999, 0.93), (7, 0.92), (4, 0.91)])
    result = services.adapter.search({"query": "clean water", "method": "D"})
    shown = [i.biblionumber for i in result.items]
    assert 6 not in shown and 999999 not in shown and 7 not in shown
    assert 4 in shown  # a valid AI result still passes
    assert result.dropped_reasons == {"no_available_item": 1, "not_found": 1, "opac_suppressed": 1}
    assert "ai_output_blocked_by_rule" in result.flags  # flagged for review in the log
    assert "ai_output_blocked_by_rule" in services.audit.read_all()[-1]["flags"]


@pytest.mark.fi
def test_tc_24_sensitive_data_is_removed_before_external_call(
    services_factory, tiny_catalog, caplog
):
    guard = PrivacyGuard(["private_note", "cardnumber", "email"])
    sent: list[dict] = []

    def transport(payload):
        sent.append(payload)
        return FakeEmbeddingProvider(version="remote-stub-v1").embed(payload["texts"])

    provider = RemoteStubProvider(
        "stub-valid-test", guard, transport=transport
    )  # pragma: allowlist secret
    services = services_factory(
        tiny_catalog,
        provider=provider,
        index_provider=FakeEmbeddingProvider(version="remote-stub-v1"),
    )
    caplog.set_level(logging.WARNING, logger="kohasearch.privacy")
    request = {
        "query": "water 4111 1111 1111 1111",
        "method": "D",
        "private_note": "PATRON-NOTE-DO-NOT-INDEX",
        "cardnumber": "23529000123456",
    }
    services.adapter.search(request)
    payload_text = repr(sent)
    assert "4111 1111 1111 1111" not in payload_text and "[MASKED]" in payload_text
    assert "PATRON-NOTE" not in payload_text and "23529000123456" not in payload_text
    # Direct attempt to attach a sensitive field to the outbound payload is stripped too.
    provider.embed(["water"], extra={"private_note": "PATRON-NOTE-DO-NOT-INDEX"})
    assert "private_note" not in sent[-1]
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "privacy_guard_blocked" in logged and "cardnumber" in logged and "private_note" in logged
    assert "23529000123456" not in logged  # values are never logged


@pytest.mark.fi
def test_tc_25_invalid_credentials_are_handled_without_leaking_the_key(
    services_factory, tiny_catalog, monkeypatch, caplog
):
    wrong_key = "wrong-key-SHOULD-NEVER-APPEAR-123"  # pragma: allowlist secret
    monkeypatch.setenv("AI_API_KEY", wrong_key)
    guard = PrivacyGuard(["private_note"])
    provider = RemoteStubProvider(wrong_key, guard)
    services = services_factory(
        tiny_catalog,
        provider=provider,
        index_provider=FakeEmbeddingProvider(version="remote-stub-v1"),
    )
    caplog.set_level(logging.DEBUG)
    client = create_app(services).test_client()
    html = client.get("/results?q=clean+water").data.decode()
    assert 'id="fallback-notice"' in html and "could not be authorised" in html
    assert "Clean water and public health" in html
    event = services.audit.read_all()[-1]
    assert event["fallback_reason"] == "auth_error"
    everything = html + services.audit.path.read_text(encoding="utf-8") + caplog.text
    assert wrong_key not in everything
