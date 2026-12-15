# Koha AI Search: simulation prototype (CSE325 Assignment 3)

> **This is a simulation.** It reproduces the Koha 25.11 OPAC catalog-search path (selected tables `biblio`, `biblio_metadata`, `items`, `branches` and the search flow) in **Python 3.12+ and SQLite**. It is **not Koha** and does not run Koha code. The catalog uses public Open Library metadata. Branches, items, suppression flags and private notes are **synthetic**. See `docs/DATA_CARD.md`.

**Group:** Muhammad Hassan Khan (FA23-BSE-070), Muhammad Talal Nasir (FA23-BSE-079).

## What it does
A patron search can run one of four methods:
- **A:** standard keyword search (FTS5, AND over title, author and subjects)
- **B:** tuned keyword search (stemming, stop words, synonyms, OR fallback)
- **C:** dense semantic search only (local sentence-embedding model)
- **D:** hybrid: A and C fused with Reciprocal Rank Fusion (k = 60)

Every result then passes the visibility rules: suppressed records, withdrawn-only records and branch limits are removed. An uncertainty display rule labels results as "Exact match" or "AI related (tentative)", or sends them to a librarian review queue.

If the semantic stage fails or takes over 700 ms, the patron gets standard results and a notice.

The model runs **locally on CPU**. No paid API is used and no query text leaves the machine.

Architecture: `docs/ARCHITECTURE.md`. Decisions and deviations: `docs/DECISIONS.md`.

## Setup (Windows, no `make`)
```powershell
py -3 -m venv .venv             # Python 3.12 or newer; developed on 3.14.5
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pip install -e .
Copy-Item .env.example .env     # then fill in your own random values (see below)
```
Fill `.env` with **random values of your own**. Never commit `.env`; `.gitignore` already lists it. For example:
`python -c "import secrets; print(secrets.token_hex(24))"`.
- **Required:** `QUERY_HASH_SALT`, `FLASK_SECRET_KEY` and `REVIEWER_TOKEN`.
- **Optional:** `AI_API_KEY` is only used by the remote-stub provider in tests and can stay empty.

On Linux/macOS the same steps are available as `make setup`, `make data`, and so on. Elsewhere, use `python scripts/tasks.py <target>`.

## Run the pipeline
| Step | Command | Measured on this machine (Windows 11, CPU) |
|---|---|---|
| 1. Stream Open Library dumps → `data/raw/` | `python scripts/tasks.py fetch` | Network-bound. The two fetches completed 35 minutes apart (`data/raw/fetch_manifest.json`); total time not recorded. |
| 2. Build the catalog (8,000 records, seed 42) | `python scripts/tasks.py data` | 12 s |
| 3. Build the semantic index | `python scripts/tasks.py index` | 764 s build with `torch_threads: 1`, plus 74 s cold start on the first run (includes model download) |
| 4. Draft queries (dev/test split fixed here) | `python scripts/tasks.py queries` | Not timed |
| 5. Build the blind judging pool | `python scripts/tasks.py pool` | Not timed |
| 6. Evaluation harness (dev split) | `python scripts/tasks.py eval` | Not timed |
| Tests, fast (no real model) | `python scripts/tasks.py test` | about 21 s |
| Tests, all + coverage + JUnit | `python scripts/tasks.py test-all` then `python scripts/tasks.py report` | about 2 min 5 s |
| Lint, secrets, import graph | `python scripts/tasks.py lint`, `secrets`, `import-graph` | Not timed (secret scan: 8.1 s) |
| Web UI | `python scripts/tasks.py web`, then open http://127.0.0.1:5000 | |
| CLI search | `python -m kohasearch.cli search "growing vegetables" --method D` | |

**Reviewer pages:** `/review` and `/admin/ai-log` need the reviewer role. This is a documented stub: log in at `/login` with the `REVIEWER_TOKEN` from your `.env`.

## Status
- **Built:** catalog simulation, rules, baselines A and B, semantic index, adapter with fallback, sidecar store, review queue, audit log, web UI (S1–S7), CLI, evaluation harness, load test.
- **Tests:** all 39 lecturer test cases pass. The full suite gives 76 passed, including the real-model tests (`reports/test_report.md`, `reports/junit.xml`).
- **Evaluation results are not included until the evaluation is run with human relevance labels.**
  - `data/eval/judging_pool.csv` is ready, and every `relevant` cell is empty.
  - Recall@10 and nDCG@10 are **Not run**. `run_eval.py` refuses to compute them until `data/eval/qrels.csv` exists.
  - The dev run in `results/` holds only label-free measurements: latency, zero-result rate and unauthorized-result count.
- **Thresholds:** the similarity thresholds (0.55 and 0.35) are **placeholders, not tuned**.

Current details and open items: `STATUS.md`.

## Repository map
| Path | Contents |
|---|---|
| `src/kohasearch/` | `catalog/`, `rules/`, `ai/`, `search/`, `sidecar/`, `review/`, `audit/`, `evaluation/`, `web/`, `cli.py` |
| `scripts/` | Data, index, queries, pool, eval, load test, secret scan, import graph, test report, task runner |
| `tests/` | Groups A–I matching the lecturer's 39 TCs, plus unit tests |
| `config/` | `default.yaml` (all settings) and `synonyms.yaml` |
| `data/` | `raw/` and `processed/` (generated, git-ignored) and `eval/` (queries, pool, judging guide) |
| `docs/` | ARCHITECTURE, DECISIONS, DATA_CARD, TEST_PLAN, TRACEABILITY.csv, THIRD_PARTY, AI_CODING_LOG, CONTRIBUTIONS, CODING_STANDARD, DEFECT_LOG, REFACTORING, effort_log.csv |
| `reports/` | Lint, radon, coverage, JUnit, test report, secret scan, import graph, load test, index build, CLI demo, defect evidence |
