"""Group H: user interface system tests (TC-35 to TC-37) using the Flask test client."""

from __future__ import annotations

import re

import pytest

from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.web.app import create_app

TOKEN = {"X-Reviewer-Token": "test-reviewer-token"}  # pragma: allowlist secret


def _csrf(client) -> str:
    html = client.get("/review", headers=TOKEN).data.decode()
    match = re.search(r'name="csrf" value="([0-9a-f]+)"', html)
    if match:
        return match.group(1)
    html = client.get("/login").data.decode()
    return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)


@pytest.mark.st
def test_tc_35_ai_results_are_clearly_labelled(services_factory, tiny_catalog):
    services = services_factory(
        tiny_catalog,
        overrides={"uncertainty": {"sim_threshold_high": 0.1, "sim_threshold_low": 0.05}},
    )
    client = create_app(services).test_client()
    html = client.get("/results?q=clean+water").data.decode()
    assert "<h2>Exact matches</h2>" in html
    assert "<h2>AI related (tentative)</h2>" in html
    assert 'class="label-exact">Exact match<' in html
    assert 'class="label-ai">AI related (tentative)<' in html
    assert "similarity band: high (a ranking signal, not a probability)" in html
    visible = re.sub(r"<style>.*?</style>|<[^>]+>", " ", html, flags=re.S)
    assert not re.search(r"\d\s*%", visible)  # similarity is never shown as a percentage
    detail = client.get("/record/4?label=AI+related+(tentative)").data.decode()
    assert 'id="why-shown"' in detail and "tentative suggestion" in detail


@pytest.mark.st
def test_tc_36_error_and_fallback_state_is_shown(services_factory, tiny_catalog):
    services = services_factory(tiny_catalog, provider=FakeEmbeddingProvider(mode="unavailable"))
    client = create_app(services).test_client()
    html = client.get("/results?q=rome+history").data.decode()
    assert 'id="fallback-notice"' in html
    assert "Showing standard search results." in html and "Retry" in html
    assert "The history of Rome" in html  # the user can continue the task
    assert client.get("/record/3").status_code == 200


@pytest.mark.st
def test_tc_37_user_can_accept_edit_reject_or_regenerate(services_factory, tiny_catalog):
    # Wide medium band so every semantic-only candidate goes to Pending Review.
    services = services_factory(
        tiny_catalog,
        overrides={"uncertainty": {"sim_threshold_high": 0.99, "sim_threshold_low": -1.0}},
    )
    client = create_app(services).test_client()
    client.get("/results?q=clean+drinking+water")
    pending = services.review.list_pending()
    assert len(pending) >= 4
    csrf = _csrf(client)
    actions = ["accept", "edit_note", "reject", "regenerate"]
    for candidate, action in zip(pending, actions, strict=False):
        response = client.post(
            f"/review/{candidate['candidate_id']}",
            headers=TOKEN,
            data={"action": action, "csrf": csrf, "note": "checked by librarian"},
        )
        assert response.status_code == 302 and "Saved" in response.headers["Location"]
    outcomes = {}
    for candidate, action in zip(pending, actions, strict=False):
        decisions = services.sidecar.decisions_for_candidate(candidate["candidate_id"])
        outcomes[action] = (candidate["biblionumber"], decisions[-1]["outcome"])
    assert [o for _, o in outcomes.values()] == [
        "accepted",
        "note_edited",
        "rejected",
        "regenerated",
    ]
    # The same query later: accepted record shown as reviewed, rejected record never shown.
    again = services.adapter.search({"query": "clean drinking water", "method": "D"})
    shown = {i.biblionumber: i.label for i in again.items}
    accepted_bib, rejected_bib = outcomes["accept"][0], outcomes["reject"][0]
    assert shown.get(accepted_bib) == "AI related (reviewed by librarian)"
    assert rejected_bib not in shown
