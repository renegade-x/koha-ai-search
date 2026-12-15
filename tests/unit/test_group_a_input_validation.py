"""Group A: input validation (TC-01 to TC-05). Deterministic, exact expected outputs."""

from __future__ import annotations

import pytest

from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.rules.sanitise import sanitise_query
from kohasearch.rules.validation import SearchRequest, ValidationError, validate_search_request

LIMITS = {"max_query_length": 256, "max_page": 100, "allowed_methods": ["A", "B", "C", "D"]}


def validate(data):
    return validate_search_request(data, **LIMITS)


@pytest.mark.ut
def test_tc_01_valid_input_is_accepted(services_factory, tiny_catalog):
    request = validate({"query": " clean water ", "method": "b", "branch": "MAIN", "page": "2"})
    assert request == SearchRequest(query="clean water", method="B", branch="MAIN", page=2)
    # The adapter accepts the same request and forwards it to the rules and search stages.
    services = services_factory(tiny_catalog)
    result = services.adapter.search({"query": "clean water", "method": "A"})
    assert result.status == "ok"
    assert result.items


@pytest.mark.ut
def test_tc_02_missing_required_field_is_rejected(services_factory, tiny_catalog):
    with pytest.raises(ValidationError) as info:
        validate({"method": "D"})
    assert info.value.field == "query"
    assert "required" in info.value.message
    provider = FakeEmbeddingProvider()
    services = services_factory(tiny_catalog, provider=provider)
    with pytest.raises(ValidationError):
        services.adapter.search({"method": "D", "page": 1})
    assert provider.call_count == 0  # the AI component was never called


@pytest.mark.ut
def test_tc_03_wrong_data_type_is_rejected(services_factory, tiny_catalog):
    for bad in ("abc", "1.5", 2.0, True, None, [1]):
        with pytest.raises(ValidationError) as info:
            validate({"query": "water", "page": bad})
        assert info.value.field == "page"
    with pytest.raises(ValidationError) as info:
        validate({"query": 12345})
    assert info.value.field == "query"
    # Through the web layer the user sees a message and a 400, never a stack trace.
    from kohasearch.web.app import create_app

    client = create_app(services_factory(tiny_catalog)).test_client()
    response = client.get("/results?q=water&page=abc")
    assert response.status_code == 400
    assert b"page: must be a whole number" in response.data
    assert b"Traceback" not in response.data


@pytest.mark.ut
def test_tc_04_out_of_range_value_is_rejected_and_boundaries_accepted():
    assert validate({"query": "water", "page": 1}).page == 1
    assert validate({"query": "water", "page": 100}).page == 100
    for page in (0, 101, -1):
        with pytest.raises(ValidationError):
            validate({"query": "water", "page": page})
    assert validate({"query": "a"}).query == "a"
    assert len(validate({"query": "x" * 256}).query) == 256
    for query in ("", "   ", "x" * 257):
        with pytest.raises(ValidationError) as info:
            validate({"query": query})
        assert info.value.field == "query"


@pytest.mark.ut
def test_tc_05_unsafe_or_oversized_input_is_sanitised(services_factory, tiny_catalog):
    assert sanitise_query("<script>alert('x')</script> clean <b>water</b>") == "clean water"
    assert sanitise_query('water" OR title:* ^ {x}') == "water OR title x"
    assert sanitise_query("water\x00\x07 supply") == "water supply"
    provider = FakeEmbeddingProvider()
    services = services_factory(tiny_catalog, provider=provider)
    services.adapter.search(
        {"query": "<script>alert(1)</script> clean <i>water</i>", "method": "D"}
    )
    sent = [text for call in provider.calls for text in call]
    assert sent == ["clean water"]  # only cleaned text reached the AI component
    log_text = services.audit.path.read_text(encoding="utf-8")
    assert "<script" not in log_text and "alert" not in log_text
    calls_before = provider.call_count
    with pytest.raises(ValidationError):
        services.adapter.search({"query": "water " * 2000, "method": "D"})
    assert provider.call_count == calls_before  # oversized input never sent
