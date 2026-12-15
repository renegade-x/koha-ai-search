# Architecture

**Simulation notice:** this repository simulates the Koha 25.11 OPAC catalog-search path in Python + SQLite. It is not Koha. Component and entity names are kept exactly as in Assignment 2.

## Component diagram
```mermaid
graph LR
    subgraph UI["web (Flask) S1–S7"]
        S1[Search page] --> S3[Results]
        S4[Review queue]
        S5[Record detail]
        AIlog[AI log]
    end
    S1 -->|raw request| SA[SearchAdapter]
    SA --> VAL[Validation + Sanitiser<br/>rules/validation, rules/sanitise]
    SA --> PG[PrivacyGuard<br/>rules/privacy]
    SA --> LEX[LexicalSearcher A/B<br/>SQLite FTS5]
    SA -->|query text, 700 ms budget| EP[[EmbeddingProvider interface]]
    EP -.config.-> P1[SbertLocalProvider]
    EP -.config.-> P2[SbertAltProvider]
    EP -.config/tests.-> P3[FakeEmbeddingProvider]
    EP -.tests.-> P4[RemoteStubProvider]
    SA --> VS[(VectorStore<br/>numpy, CatalogVector)]
    SA --> RF[RankFusion RRF k=60]
    SA --> VV[VisibilityValidator]
    SA --> UNC[Uncertainty rule<br/>rules/uncertainty]
    SA --> SC[(Sidecar SQLite<br/>SearchRun, SearchCandidate,<br/>SearchFeedback, ReviewDecision,<br/>ModelRegistry, CatalogVector)]
    SA --> AUD[SearchAudit JSONL]
    LEX --> CAT[(Catalog SQLite read-only<br/>biblio, biblio_metadata, items, branches)]
    VV --> CAT
    IDX[CatalogIndexer] --> CAT
    IDX --> EP
    IDX --> VS
    IDX --> REG[ModelRegistry]
    S4 --> RQ[ReviewQueue] --> SC
    EVAL[Evaluation harness] --> SA
```

The package import graph, generated from code, is in `reports/import_graph.mmd`. Layering rules:
- `rules/` and `catalog/` never import `ai/`.
- Business and web code never import a concrete provider. Only `ai/providers/__init__.create_provider` and `app_factory.py` do.

Both rules are enforced by `tests/unit/test_import_boundaries.py` and checked by `scripts/import_graph.py`.

## Request flow (method D, hybrid)
1. **Validate** (`_validate`): PrivacyGuard strips sensitive fields from the incoming mapping. `validate_search_request` checks the type, range and length of query, method, branch, itype and page. `sanitise_query` removes markup and control characters. Rejected requests are audited (`request_rejected`) and the provider is never called.
2. **Lexical** (`_lexical_stage`): FTS5 search with the configured stream (default A: AND over title, author and subjects; B adds stemming, stop words, synonyms and an OR fallback). Depth 50.
3. **Semantic** (`_semantic_stage`): embeds the query in a worker thread with a 700 ms budget and takes the cosine top-50 from the VectorStore.
   - The stale-index guard compares the provider's model version and dimension with the index.
   - Any failure sets a fallback reason: `ai_disabled`, `provider_unavailable`, `index_empty`, `timeout`, `malformed_response`, `auth_error` or `stale_index`.
4. **Fuse**: RRF with k = 60. One entry per biblionumber, with its source (lexical, semantic or both).
5. **Visibility** (`_visibility_stage`): the whole fused list goes through VisibilityValidator.
   - It drops suppressed records, records without an available item, records outside the branch or itype limit, and unknown ids, each with a reason.
   - If any AI-sourced id was dropped, the flag `ai_output_blocked_by_rule` is set.
6. **Display rule** (`_display_stage`): each semantic-only candidate gets a similarity band.
   - high: shown as "AI related (tentative)"
   - medium: Pending Review (not shown)
   - low: dropped
   - A librarian decision for the same query hash overrides the band: accepted becomes "AI related (reviewed by librarian)"; rejected is never shown.
   - Lexical or both: "Exact match".
7. **Store** (`_store_stage`): SearchRun (query hash, method, status, model_version) and SearchCandidate rows. If the store fails, the search is not broken; the flag `sidecar_write_failed` is set.
8. **Page**: one page of 10, with titles read from the catalog.
9. **Audit** (`_audit_stage`): one JSONL line with run id, query hash, method, status, model version, index build time, counts, drop reasons, fallback reason, latency per stage and a similarity summary. It never holds the raw query, identity or keys.

## Tables: unchanged / modified / new
| Table | Store | Status vs Koha / A2 |
|---|---|---|
| biblio | catalog | **Simulated Koha table.** Koha column names kept. Added convenience columns `subjects` and `summary`, plus `opac_suppressed` (simulation, not the exact Koha field) and `private_note` (synthetic test column). |
| biblio_metadata | catalog | Simulated. `metadata` is JSON, **not MARC**. |
| items | catalog | Simulated, unchanged column names; synthetic rows. |
| branches | catalog | Simulated, unchanged column names; synthetic rows. |
| biblio_fts, biblio_fts_stem | catalog | New (search simulation only; stands in for Zebra/Elasticsearch). |
| ModelRegistry | sidecar | New (A2 entity), unchanged from A2. |
| CatalogVector | sidecar | New (A2 entity). The vectors themselves are kept in `data/processed/vectors/` as numpy; the table holds the per-record text checksum and model version. |
| SearchRun | sidecar | New (A2 entity), **modified: `model_version` column added** (DECISIONS 2026-12-11). |
| SearchCandidate | sidecar | New (A2 entity). |
| SearchFeedback | sidecar | New (A2 entity). |
| ReviewDecision | sidecar | New (A2 entity). |

The catalog is opened **read-only** (SQLite `mode=ro` URI). TC-19 checks that AI processing never changes it.

## Screens (A2 S1–S7)
| Screen | Route | Notes |
|---|---|---|
| S1 Search | `/` | Query, method, branch, "standard search only" switch |
| S2 Processing | `/search` | Interstitial, then redirect to results |
| S3 Results | `/results` | Labels "Exact match", "AI related (tentative)" and "AI related (reviewed by librarian)"; no raw scores |
| S4 Review queue | `/review` | Reviewer only: accept, reject, edit note, regenerate |
| S5 Record detail | `/record/<id>` | "Why shown"; hidden records return 404 |
| S6 Fallback notice | `/results` | Shown when `fallback_used` |
| S7 Empty state | `/results` | No results; suggests the standard method |
| AI log | `/admin/ai-log` | Reviewer only; audit lines (hashes, not queries) |
