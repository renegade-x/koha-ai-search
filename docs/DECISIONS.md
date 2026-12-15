# Design decisions (dated)

Each entry says what was decided and why. Where an entry deviates from Assignment 1 or 2, it says so.

| Date | Decision | Reason | Deviation? |
|---|---|---|---|
| 2026-12-11 | Build a faithful **Python/SQLite simulation** of the Koha catalog-search path instead of installing Koha. | Koha is Perl, the deadline was two days away, and Assignment 3 allows "a faithful simulation". | Yes (A1/A2 assumed real Koha) |
| 2026-12-11 | Use **Python 3.12+** instead of Perl (the pinned numpy 2.5.5 does not support 3.11). | The prototype is a simulation; Python has the embedding libraries we need. Tested on Python 3.14.5. | Yes |
| 2026-12-11 | Data source: Open Library dumps, streamed. | The preferred route in the brief; no authorised library export was available (A1 wanted one). | Yes (A1 preferred an authorised export) |
| 2026-12-11 | Default model: `sentence-transformers/all-MiniLM-L6-v2` at revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41. Swap-test model: `paraphrase-MiniLM-L3-v2` at revision 4ca70771034acceecb2e72475f72050fcdde4ddc. | Small, CPU-friendly, Apache-2.0, and a local model as A1 chose. Both revisions were read from the Hugging Face API. | No |
| 2026-12-11 | Fusion: **RRF with k = 60**. Ties go to the better lexical rank, then the lower biblionumber. Scores use exact fractions. | k = 60 follows Cormack et al. (2009) as cited in A2. Exact fractions keep tie-breaks deterministic. | No |
| 2026-12-11 | The lexical stream inside hybrid D is **configurable; default A**. | Default A stays faithful to the A1/A2 design (normal Koha search + semantic). Method B is available for a second report. | No |
| 2026-12-11 | Baselines A and B search **title, author and subjects; summary is excluded**. | We could not verify that Koha's default keyword indexing covers summary/notes. Excluding it is conservative but **may make A weaker than real Koha** (threat to validity). Setting `search.lexical_fields` lets us test the alternative. | No |
| 2026-12-11 | Baseline B: Porter stemming, stop-word list, synonyms from `config/synonyms.yaml` (12 groups, drafted by Claude Code, to be reviewed by T06 owner), and AND to OR when AND returns fewer than 3 results. | These are documented non-AI tuning options (A1 section 7.1). | No |
| 2026-12-11 | **Similarity thresholds are PLACEHOLDERS: high = 0.55, low = 0.35.** Not tuned. | There are no labels yet. They must be chosen on DEV queries only and recorded here with a date, and never tuned on the test split. | Open |
| 2026-12-11 | At a threshold, `>=` is accept. Similarity is rounded to 6 decimals before comparison. | Gives deterministic behaviour at the boundary (TC-29). | No |
| 2026-12-11 | Method C (dense only) is evaluated **without** the uncertainty display rule. D is evaluated as the patron sees it (with the rule), and also as `D_raw` without it. | C is a pure retrieval baseline. Reporting both D variants separates fusion quality from the display rule. | New |
| 2026-12-11 | **Added a `model_version` column to SearchRun.** | REQ-10/R06 need the model version stored with each AI result. Entity names are unchanged; one field was added. | Yes (A2 field list) |
| 2026-12-11 | ReviewDecision `outcome` values are accepted, rejected, note_edited and regenerated. "Regenerate" re-embeds the record with the current model. | The raw query is never stored, so the search itself cannot be re-run. | Clarification |
| 2026-12-11 | A review decision applies to later searches with the **same query hash**: accepted shows "AI related (reviewed by librarian)", rejected is never shown. | A2 says a decision can "approve or reject the suggestion for later searches". | No |
| 2026-12-11 | Retention order: decisions older than 90 days, then feedback of expired runs, then candidates of expired runs that no remaining decision references, then empty expired runs. | Foreign keys: a 90-day decision must keep its candidate. | Clarification |
| 2026-12-11 | Access control is a **documented stub** (token in env `REVIEWER_TOKEN`, signed Flask session). | Real Koha staff login is out of scope. | Stub |
| 2026-12-11 | `RemoteStubProvider` with `AI_API_KEY` exists only to test auth failure and PrivacyGuard. It makes no network calls. | The local model needs no key, but TC-24/25 must be demonstrable. | New |
| 2026-12-11 | The judging pool includes a `query_text` column (not listed in the brief). | Judges need the query beside each record. Method provenance stays in a separate file. | Small |
| 2026-12-11 | Query split: 40% dev / 60% test per group, seed 42, assigned in `make_queries.py` before any tuning. The script refuses to overwrite. | Required by the brief. | No |
| 2026-12-12 | Secret scan uses **detect-secrets** (gitleaks was not installed). Git-ignored `.env` is excluded from the tree scan. | detect-secrets installs with pip. `.env` holds real local values and is never committed. | Tool choice |
| 2026-12-12 | `ai.torch_threads: 1`. | Repeatable CPU outputs and timings. Index build is slower as a result. | No |
