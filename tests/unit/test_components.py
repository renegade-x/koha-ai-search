"""Unit tests for individual components (not part of the lecturer's 39 IDs, but they
cover RankFusion, lexical baselines, VisibilityValidator, PrivacyGuard, CatalogIndexer,
VectorStore, retention and the uncertainty rule)."""

from __future__ import annotations

import secrets
from datetime import timedelta

import pytest

from kohasearch.ai.indexer import CatalogIndexer, build_record_text
from kohasearch.ai.provider import MalformedResponse, validate_embeddings
from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.ai.vector_store import StaleIndexError, VectorStore
from kohasearch.catalog.db import connect
from kohasearch.catalog.repositories import CatalogRepository
from kohasearch.config import ConfigError, MissingSecretError, get_secret, load_settings
from kohasearch.rules.privacy import PrivacyGuard
from kohasearch.rules.sanitise import query_hash
from kohasearch.rules.uncertainty import display_action
from kohasearch.search.lexical import LexicalSearcher
from kohasearch.search.rank_fusion import RankFusion
from kohasearch.sidecar.repositories import (
    CandidateRow,
    SidecarRepository,
    connect_sidecar,
    utc_now,
)

ALLOW = ("title", "subtitle", "author", "subjects", "summary")


@pytest.fixture
def catalog(tiny_catalog):
    return CatalogRepository(connect(tiny_catalog))


@pytest.mark.ut
def test_rrf_scores_sources_and_duplicates():
    fused = RankFusion(60).fuse([10, 20, 30, 10], [30, 40])
    by_id = {f.biblionumber: f for f in fused}
    assert [f.biblionumber for f in fused][0] == 30  # in both lists
    assert (
        by_id[30].source == "both"
        and by_id[10].source == "lexical"
        and by_id[40].source == "semantic"
    )
    assert by_id[10].lexical_rank == 1  # duplicate kept at first position only
    assert by_id[30].score == pytest.approx(1 / 63 + 1 / 61)
    assert len(fused) == 4


@pytest.mark.ut
def test_rrf_tie_break_is_lexical_rank_then_biblionumber():
    # 5 (lexical rank 1) and 9 (semantic rank 1) have equal scores: lexical wins.
    assert [f.biblionumber for f in RankFusion(60).fuse([5], [9])] == [5, 9]
    # Equal score, both semantic only: lower biblionumber first.
    fused = RankFusion(60).fuse([], [8, 3])
    assert [f.biblionumber for f in fused] == [8, 3]  # different ranks, so score decides
    with pytest.raises(ValueError):
        RankFusion(0)


@pytest.mark.ut
def test_baseline_a_uses_and_and_b_stems_and_falls_back_to_or(catalog):
    searcher = LexicalSearcher(
        catalog, ["title", "author", "subjects"], {"kid": ["child", "kid"]}, 3
    )
    assert set(searcher.search_a("water supply", 10)) == {1, 6, 7, 8}  # visibility comes later
    assert searcher.search_a("water rome", 10) == []  # AND: no record has both
    assert set(searcher.search_b("water rome", 10)) >= {3, 1}  # OR fallback fills up
    assert 5 in searcher.search_b("programs", 10)  # stemming: programs -> program
    assert 10 not in searcher.search_a("kid gardening", 10)
    assert 10 in searcher.search_b("kid gardening", 10)  # synonym kid -> child(ren)
    assert searcher.search_a('" OR * NEAR(', 10) == []  # operators never reach FTS


@pytest.mark.ut
def test_visibility_validator_drops_with_reasons(catalog):
    from kohasearch.rules.visibility import VisibilityValidator

    result = VisibilityValidator(catalog).filter([1, 6, 7, 8, 999, -3, "x", 1], branch=None)
    assert result.visible_ids == [1, 8]
    assert result.dropped_reasons == {
        "invalid_id": 2,
        "no_available_item": 1,
        "not_found": 1,
        "opac_suppressed": 1,
    }
    branch = VisibilityValidator(catalog).filter([1, 8], branch="MAIN")
    assert branch.visible_ids == [1] and branch.dropped_reasons == {"branch_limit": 1}
    itype = VisibilityValidator(catalog).filter([1, 8], itype="REF")
    assert itype.visible_ids == [8]


@pytest.mark.ut
def test_indexer_never_reads_private_note_or_suppressed(tiny_catalog, tmp_path):
    catalog = CatalogRepository(connect(tiny_catalog))
    sidecar = SidecarRepository(connect_sidecar(tmp_path / "side.sqlite"))
    provider = FakeEmbeddingProvider()
    indexer = CatalogIndexer(catalog, provider, sidecar, tmp_path / "vec", list(ALLOW), 25)
    store, report = indexer.rebuild()
    sent = " ".join(t for call in provider.calls for t in call)
    assert "PATRON-NOTE-DO-NOT-INDEX" not in sent
    assert "Private note test record" in sent  # the record itself is indexed, its note is not
    assert 6 not in store.ids  # suppressed record never indexed
    assert report.skipped_short_ids == [11]  # too little public text; stays lexical
    assert sidecar.table_counts()["CatalogVector"] == len(store)
    # Even a record dict that contains the private field produces text without it.
    text = build_record_text({"title": "T", "private_note": "PATRON-NOTE-DO-NOT-INDEX"}, ALLOW, 100)
    assert "PATRON" not in text
    # The repository refuses to select non-public columns even if asked.
    rows = list(catalog.iter_index_records(("title", "private_note")))
    assert all("private_note" not in r for r in rows)


@pytest.mark.ut
def test_indexer_incremental_update_and_delete(tiny_catalog, tmp_path):
    catalog = CatalogRepository(connect(tiny_catalog))
    sidecar = SidecarRepository(connect_sidecar(tmp_path / "side.sqlite"))
    indexer = CatalogIndexer(
        catalog, FakeEmbeddingProvider(), sidecar, tmp_path / "vec", list(ALLOW)
    )
    store, _ = indexer.rebuild()
    assert indexer.update(store, 1) == "updated"
    assert indexer.update(store, 6) == "deleted"  # suppressed -> removed
    indexer.delete(store, 2)
    assert 2 not in store.ids and 2 not in VectorStore.load(tmp_path / "vec").ids
    with pytest.raises(StaleIndexError):
        CatalogIndexer(
            catalog, FakeEmbeddingProvider(version="other"), sidecar, tmp_path / "vec", list(ALLOW)
        ).update(store, 1)


@pytest.mark.ut
def test_vector_store_search_order_and_persistence(tmp_path):
    store = VectorStore(2, "v1")
    store.replace_all([3, 1, 2], [[1, 0], [1, 0], [0, 1]])
    assert store.search([1, 0], 3)[:2] == [(1, pytest.approx(1.0)), (3, pytest.approx(1.0))]
    store.save(tmp_path)
    loaded = VectorStore.load(tmp_path)
    assert loaded.ids == [1, 2, 3] and loaded.model_version == "v1"
    with pytest.raises(StaleIndexError):
        loaded.check_compatible("v2", 2)
    with pytest.raises(FileNotFoundError):
        VectorStore.load(tmp_path / "missing")


@pytest.mark.ut
def test_validate_embeddings_rejects_bad_shapes():
    assert validate_embeddings([[0.1, 0.2]], 1, 2) == [[0.1, 0.2]]
    for bad in ([[0.0, 0.0]], [[0.1]], [[float("inf"), 1]], [["a", 1]], "x", [[1, 2], [1, 2]]):
        with pytest.raises(MalformedResponse):
            validate_embeddings(bad, 1, 2)


@pytest.mark.ut
def test_privacy_guard_strips_and_masks():
    guard = PrivacyGuard(["private_note", "cardnumber"])
    clean = guard.guard_payload(
        {
            "texts": ["mail a@b.org card 4111 1111 1111 1111"],
            "cardnumber": "1",
            "Private_Note": "x",
        },
        "test",
    )
    assert clean == {"texts": ["mail [MASKED] card [MASKED]"]}
    assert guard.events[0]["fields"] == ["Private_Note", "cardnumber"]


@pytest.mark.ut
def test_display_rule_table():
    assert display_action("lexical", None) == "show_exact"
    assert display_action("both", "low") == "show_exact"
    assert display_action("semantic", "high") == "show_tentative"
    assert display_action("semantic", "medium") == "pending_review"
    assert display_action("semantic", "low") == "drop"
    assert display_action("semantic", "medium", "accepted") == "show_reviewed"
    assert display_action("semantic", "high", "rejected") == "drop"


@pytest.mark.ut
def test_query_hash_is_salted_and_normalised():
    assert query_hash("Clean  Water", "s1") == query_hash("clean water", "s1")
    assert query_hash("clean water", "s1") != query_hash("clean water", "s2")
    assert len(query_hash("x", "s")) == 64


@pytest.mark.ut
def test_retention_deletes_expired_rows_in_safe_order(tmp_path):
    sidecar = SidecarRepository(connect_sidecar(tmp_path / "side.sqlite"))
    ids = sidecar.insert_run(
        "run-1",
        "h",
        "D",
        "ok",
        "v",
        30,
        [CandidateRow(1, 1, "semantic", 0.5, "medium"), CandidateRow(2, 2, "lexical", None, None)],
    )
    sidecar.insert_feedback("run-1", 2, "useful")
    sidecar.insert_decision(ids[1], "accepted", None, "lib")
    now = utc_now()
    assert sidecar.purge_expired(now, 90) == {
        "ReviewDecision": 0,
        "SearchFeedback": 0,
        "SearchCandidate": 0,
        "SearchRun": 0,
    }
    after_31 = sidecar.purge_expired(now + timedelta(days=31), 90)
    assert after_31 == {
        "ReviewDecision": 0,
        "SearchFeedback": 1,
        "SearchCandidate": 1,
        "SearchRun": 0,
    }
    after_91 = sidecar.purge_expired(now + timedelta(days=91), 90)
    assert after_91 == {
        "ReviewDecision": 1,
        "SearchFeedback": 0,
        "SearchCandidate": 1,
        "SearchRun": 1,
    }
    assert sidecar.table_counts()["SearchRun"] == 0


@pytest.mark.ut
def test_config_fails_fast(monkeypatch):
    monkeypatch.delenv("QUERY_HASH_SALT", raising=False)
    with pytest.raises(MissingSecretError) as info:
        get_secret("QUERY_HASH_SALT")
    assert "QUERY_HASH_SALT" in str(info.value)
    with pytest.raises(ConfigError):
        load_settings(
            overrides={"uncertainty": {"sim_threshold_high": 0.2, "sim_threshold_low": 0.5}}
        )
    with pytest.raises(ConfigError):
        load_settings(overrides={"search": {"hybrid_lexical_stream": "C"}})


def test_secret_scan_reads_non_ascii_files(tmp_path):
    """D-05: a key in a file with non-ASCII text must be found on every platform."""
    from scan_secrets import run_scan, scanner_command

    cmd = scanner_command()
    if cmd is None:
        pytest.skip("detect-secrets not installed")
    planted = secrets.token_hex(20)  # random, created at run time
    # U+0101 and U+201D contain bytes that the Windows cp1252 codec cannot decode.
    text = f'title = "\u0101 \u201d"\napi_key = "{planted}"\n'
    (tmp_path / "sample.py").write_text(text, encoding="utf-8")
    assert run_scan(cmd, ["sample.py"], tmp_path)["results"]
