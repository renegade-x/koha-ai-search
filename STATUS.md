# STATUS (15 Dec 2026)

## Done and verified by real runs
| Item | Result | Evidence |
|---|---|---|
| Data fetch (Open Library dumps 2026-11-30, streamed) | 38,000 works kept (30,000 with text); 39,391 of 39,395 authors found | `data/raw/fetch_manifest.json`, `data/raw/dump_head_check.txt` |
| Catalog build (`--n 8000 --seed 42`) | 8,000 records, 16,061 synthetic items, 259 suppressed. A rebuild gives the same SHA-256 (`05ef87c8…`). | `data/processed/cleaning_report.json`, `build_manifest.json`, `docs/DATA_CARD.md` |
| Semantic index (all-MiniLM-L6-v2 @1110a243) | 7,739 records indexed (259 suppressed records excluded, 2 too short). Build 764.5 s on 1 CPU thread; index 11.9 MB; RSS 839 MB after build. | `reports/index_build_sbert_local.json` |
| CLI demo | Methods A, B, C and D, plus D with a branch limit | `reports/demo/cli_demo_run.txt` |
| Queries + judging pool | 84 drafted queries (6 groups × 14; dev 36 / test 48). Pool: 1,455 rows, every `relevant` cell empty. | `data/eval/` |
| Dev evaluation run (label-free) | Zero-result rate: A 52.8%, B 0%, C 0%, D 16.7%, D_raw 0%. Unauthorized results: 0 for all. p95 latency: A 14.5 ms, B 17.6 ms, C 42.4 ms, D 40.4 ms. | `results/20261211T220355Z_dev/metrics.json` |
| Load test (method D, real model) | 60 sequential: p95 42.6 ms, 0 errors. 100 over 10 threads: p95 231.6 ms, 0 errors, 100 unique run ids. | `reports/load_test_output.txt` |
| Full test suite incl. real-model tests | **76 passed**; all 39 lecturer TCs Pass | `reports/pytest_full_output.txt`, `reports/junit.xml`, `reports/test_report.md` |
| Coverage (statements + branches) | rules 96%, search 95%, sidecar 92%, ai 95% | `reports/coverage_by_package.md`, `reports/coverage.xml` |
| Lint | `ruff check` clean; 65 files formatted | `reports/lint_report.txt` (first run: `lint_report_initial.txt`, 98 findings) |
| Complexity | Average A (3.08). `SearchAdapter.search` went from F (59) to B (10). | `reports/radon_cc.txt`, `radon_mi.txt`, `docs/REFACTORING.md` |
| Import graph | 33 package edges; no layering violations | `reports/import_graph.mmd`, `.dot` |
| Secret scan (detect-secrets) | 0 findings in the working tree and the git history. Until D-05 was fixed on 15 Dec, files with non-ASCII text were silently skipped on Windows, so earlier clean results were not reliable. Three data-hash files are left out of the history scan (`HISTORY_EXCLUDES`). | `reports/secret_scan.json` |
| Defects | D-01 to D-05 found and fixed, each retested | `docs/DEFECT_LOG.md` |

## Not done: needs the humans
1. **Commits by Talal.** The repository is at https://github.com/renegade-x/koha-ai-search. The first commits are all from Hassan's identity (`docs/CONTRIBUTIONS.md`). Talal reviews T06, T08, T09, T10 and T11 and commits changes from Talal's own identity.
2. **Review the queries** in `data/eval/queries.csv`. They were drafted by a script; some are unnatural, for example Q001. Then rebuild the pool if anything changed.
3. **Relevance judging** by two judges (`data/eval/JUDGING_GUIDE.md`), then Cohen's kappa and `data/eval/qrels.csv`. **Recall@10, nDCG@10, the paired bootstrap and the R07 gate are Not run.**
4. **Tune the thresholds** (0.55 / 0.35 are placeholders) on **dev** labels only, and record the result in `DECISIONS.md`. With the placeholders, D shows few AI results: for the demo query "books about growing vegetables at home", 5 results were shown and 45 candidates went to Pending Review. D's 16.7% zero-result rate versus 0% for D_raw comes from this rule.
5. **Tune baseline B** (T06). The demo shows an off-topic B result ("Bake a snake") for a gardening query. Review `config/synonyms.yaml`.
6. **Run the test-split evaluation** once, after tuning: `python scripts/run_eval.py --split test`.
7. **Fill in hours** in `docs/effort_log.csv` and `docs/CONTRIBUTIONS.md`.
8. **Write the Assignment 3 report** (not part of this repository's scope).

## Not measurable in the prototype
- **R09** (99.5% availability over a 30-day pilot) and **R12** (monthly librarian review) are a pilot measurement and a process. Only the supporting tooling exists.
- **Real Koha staff login** is replaced by a documented token stub.

## Unverified assumptions
- Baseline A excludes summary text. We did not verify whether Koha's default keyword index covers notes. This may make A weaker than real Koha.
- The English-language filter on Open Library works is heuristic.
- Python 3.11 is not supported: the pinned numpy 2.5.5 needs 3.12 or newer. Local runs used 3.14.5.
