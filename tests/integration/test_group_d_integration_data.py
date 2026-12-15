"""Group D: integration and data (TC-15 to TC-19)."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from conftest import env_secret_values
from helpers import FIXED_QUERY, fixed_similarity_setup
from kohasearch.catalog.db import connect
from kohasearch.web.app import create_app

LOW_THRESHOLDS = {"uncertainty": {"sim_threshold_high": 0.1, "sim_threshold_low": 0.05}}


@pytest.mark.st
def test_tc_15_complete_operation_from_input_to_final_result(services_factory, tiny_catalog):
    services = services_factory(tiny_catalog, overrides=LOW_THRESHOLDS)
    client = create_app(services).test_client()
    page = client.get("/")
    assert b'name="q"' in page.data
    processing = client.get("/search?q=clean+water")
    assert processing.status_code == 200 and b"Searching" in processing.data
    response = client.get("/results?q=clean+water")
    html = response.data.decode()
    assert response.status_code == 200
    assert "Exact match" in html
    assert "AI related (tentative)" in html  # AI label on the final result
    runs = services.sidecar.table_counts()
    assert runs["SearchRun"] == 1 and runs["SearchCandidate"] >= 1


@pytest.mark.it
def test_tc_16_ai_result_is_stored_with_its_metadata(services_factory, tiny_catalog):
    services, _ = fixed_similarity_setup(services_factory, tiny_catalog, 0.8)
    result = services.adapter.search({"query": FIXED_QUERY, "method": "D"})
    run = services.sidecar.get_run(result.run_id)
    assert run["model_version"] == "fake-2d" and run["created_at"] and run["expires_at"]
    assert run["method"] == "D" and len(run["query_hash"]) == 64
    candidate = services.sidecar.get_candidates(result.run_id)[0]
    assert candidate["biblionumber"] == 4  # link to the source record
    assert candidate["source"] == "semantic"  # prediction
    assert candidate["similarity"] == pytest.approx(0.8, abs=1e-6)  # confidence signal
    assert candidate["uncertainty_band"] == "high"
    exists = services.catalog.get_records([candidate["biblionumber"]])
    assert 4 in exists  # the logical link resolves in the catalog


@pytest.mark.it
def test_tc_17_logging_is_complete_and_safe(services_factory, tiny_catalog):
    services = services_factory(tiny_catalog)
    query = "clean drinking water for towns"
    result = services.adapter.search({"query": query, "method": "D"})
    event = services.audit.read_all()[-1]
    assert event["run_id"] == result.run_id
    assert event["model_version"] == "fake-v1"
    for key in (
        "query_hash",
        "lexical_count",
        "semantic_count",
        "fused_count",
        "dropped_count",
        "latency_ms",
        "fallback_reason",
        "similarity_summary",
        "index_built_at",
    ):
        assert key in event
    assert event["similarity_summary"]["max"] is not None
    raw = services.audit.path.read_text(encoding="utf-8")
    assert query not in raw and "drinking" not in raw  # no raw query text
    for secret in env_secret_values():
        assert secret not in raw  # no keys or salts


@pytest.mark.it
def test_tc_18_human_review_decision_is_saved_as_feedback(services_factory, tiny_catalog):
    services = services_factory(
        tiny_catalog,
        overrides={"uncertainty": {"sim_threshold_high": 0.99, "sim_threshold_low": 0.01}},
    )
    services.adapter.search({"query": "clean drinking water", "method": "D"})
    pending = services.review.list_pending()
    assert len(pending) >= 2
    first, second = pending[0]["candidate_id"], pending[1]["candidate_id"]
    services.review.accept(first, "librarian-7")
    services.review.edit_note(second, "librarian-7", "Related: covers water quality, not cities")
    d1 = services.sidecar.decisions_for_candidate(first)
    d2 = services.sidecar.decisions_for_candidate(second)
    assert (
        d1[0]["outcome"] == "accepted"
        and d1[0]["reviewer_id"] == "librarian-7"
        and d1[0]["reviewed_at"]
    )
    assert d2[0]["outcome"] == "note_edited"
    assert d2[0]["note"] == "Related: covers water quality, not cities"  # corrected value kept


def _catalog_fingerprint(path) -> str:
    conn = sqlite3.connect(path)
    digest = hashlib.sha256()
    for table in ("biblio", "biblio_metadata", "items", "branches"):
        for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1"):
            digest.update(repr(row).encode())
    conn.close()
    return digest.hexdigest()


@pytest.mark.it
def test_tc_19_existing_records_unchanged_by_ai_processing(services_factory, tiny_catalog):
    before = _catalog_fingerprint(tiny_catalog)
    services = services_factory(tiny_catalog, overrides=LOW_THRESHOLDS)
    for query in ("water", "clean drinking water", "rome history", "python"):
        for method in "ABCD":
            services.adapter.search({"query": query, "method": method})
    for candidate in services.review.list_pending()[:2]:
        services.review.accept(candidate["candidate_id"], "librarian")
    assert _catalog_fingerprint(tiny_catalog) == before
    readonly = connect(tiny_catalog, read_only=True)
    with pytest.raises(sqlite3.OperationalError):
        readonly.execute("UPDATE biblio SET title = 'changed' WHERE biblionumber = 1")
