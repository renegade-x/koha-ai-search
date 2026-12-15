# AI coding log

**Tool:** Claude Code (Anthropic), working in this repository on 11–12 and 15 Dec 2026 from the brief written by the group (`brief.md`, kept locally, not published).

**What it did:** Claude Code drafted the code, tests, scripts and documentation. It also ran the data pipeline, index build, tests, evaluation harness and scans in this folder.

**What it did not do:** it did not judge relevance or tune thresholds. On 15 Dec 2026 it made the first commits and pushed them at Hassan's request, under Hassan's identity with a co-author line. Each group member must review the parts they own (see `CONTRIBUTIONS.md`), understand them and commit their changes under their own identity.

Only real events from these sessions are listed. Each line says who caught the problem.

## Mistakes caught
| # | What went wrong | Caught by | How it was fixed | Evidence |
|---|---|---|---|---|
| 1 | Claude first wrote **made-up** Hugging Face revision hashes for both models in `config/default.yaml`. | Claude (self-check before first use) | Replaced with the real commit hashes read from the Hugging Face API: `1110a243…` (MiniLM-L6) and `4ca70771…` (MiniLM-L3). | `config/default.yaml`, `THIRD_PARTY.md` |
| 2 | **Product defect D-01:** Claude's ReviewQueue cleaned librarian notes with the *query* sanitiser, which removed punctuation such as `:`. | Test TC-18 failed | New `sanitise_note`. | `DEFECT_LOG.md`, `reports/defects/` |
| 3 | **Defect D-02:** the secret-scan exclude regex used `/`, which never matches Windows paths, so detect-secrets crawled `.venv` and hung for over 10 minutes. | Claude, while investigating the hung TC-33 run | Explicit file list built with `pathlib`. | `DEFECT_LOG.md` |
| 4 | **Defect D-03:** after a local `.env` was created, the tree scan reported it. | TC-33 failed | `.env` excluded by name. It is git-ignored and never committed. | `DEFECT_LOG.md` |
| 5 | Wrong test expectations in TC-08, TC-15, TC-35 and TC-37. The tests were wrong, not the product. | Test runs; Claude checked each against the data | Expectation corrected and reason recorded. No requirement assertion was weakened. | `DEFECT_LOG.md` (second table) |
| 6 | The first secret scan flagged three things: the model revision hashes, a test-only env value in `tests/conftest.py`, and literal placeholder values written into `.github/workflows/ci.yml`. | detect-secrets | Inline `pragma: allowlist secret` on hashes and test values. CI now generates random values at run time instead of literals. | `reports/secret_scan_initial_3_false_positives.json` |
| 7 | Claude's first draft of `SearchAdapter.search` was one 242-line method (radon CC 59). It held a dead branch (`elif ... standard_only: outcome.reason = None`) and an unused constant. | radon report | Refactored into named stages (CC 10). | `REFACTORING.md` |
| 8 | 98 lint findings on the first `ruff check` of the draft. Most were long lines; there were also import-order and naming issues. | ruff | `ruff format`, `ruff --fix`, and manual fixes; justified ignores are listed in `pyproject.toml`. | `reports/lint_report_initial.txt` vs `reports/lint_report.txt` |
| 9 | **Defect D-05:** Claude reported the secret scan as clean on Windows, but the scanner was silently skipping files it could not decode. | The first CI run on Linux | UTF-8 mode, plus a regression test with a planted random key. | `DEFECT_LOG.md` |
| 10 | The README said Python 3.11 works, but the pinned numpy 2.5.5 needs 3.12 or newer. | Claude, checking package metadata before the first push | README, `pyproject.toml` and DECISIONS now say 3.12+. | `pyproject.toml` |

## Things the humans must still check
- **Synonyms:** `config/synonyms.yaml` was drafted by Claude. T06 owner to review.
- **Queries:** the 84 queries in `data/eval/queries.csv` were drafted by a script from catalog text. They are not from patrons, and some are unnatural (for example Q001). Review them before judging.
- **Thresholds:** 0.55 and 0.35 are placeholders. With them, most AI candidates in the demo went to Pending Review (`reports/demo/cli_demo_run.txt`).
- **Baseline B noise:** B returned an unrelated title ("Bake a snake") for a vegetable-growing query in the demo, probably from synonym expansion or the OR fallback. T06 owner to inspect.
- **Remaining complexity:** `evaluation/harness.py::compute_metrics` still has radon CC E (33). It is a candidate for the next refactor.
