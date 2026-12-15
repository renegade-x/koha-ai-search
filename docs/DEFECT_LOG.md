# Defect log

Only defects that really happened are listed. All four were fixed before the first commit, so there is no separate commit for each fix. The hash is the commit that first contains the fixed code.

| ID | Failed test | Description | Cause found | Fix | Retest result |
|---|---|---|---|---|---|
| D-01 | TC-18 `test_tc_18_human_review_decision_is_saved_as_feedback` | A librarian's corrected note was not stored as written: "Related: covers ..." was saved as "Related covers ...". Evidence: `reports/defects/D-01_failing_run.txt`. | `ReviewQueue._clean_note` used `sanitise_query`, which removes punctuation meant to be unsafe in search queries. | Added `sanitise_note` in `rules/sanitise.py`, which removes markup and control characters only and keeps punctuation (templates autoescape on display). `review/queue.py` now uses it. First committed in 9a82405 and 86fa53d. | Pass. Evidence: `reports/defects/D-01_retest.txt`. |
| D-02 | TC-33 `test_tc_33_no_secrets_in_the_repository` | The secret scan never finished: the test hung for over 10 minutes and had to be stopped. | `scripts/scan_secrets.py` excluded `.venv` with a regex written with `/`, but on Windows detect-secrets reports paths with `\`. So it scanned thousands of files in `.venv`. | Build the file list in Python with `pathlib` (separator-independent) and pass it to detect-secrets explicitly. First committed in 8b53916. | Pass (scan took 8.1 s when timed on 12 Dec 2026). |
| D-03 | TC-33 | After a local `.env` was created, the scan reported its (real, random) values as secrets. | The tree scan included the git-ignored `.env`. The detection was correct, but the file is never committed. | Exclude `.env` by name in `tree_files()`. `.gitignore` already lists it, and TC-33 still asserts that. First committed in 8b53916. | Pass. |
| D-04 | TC-33 `test_tc_33_no_secrets_in_the_repository` | After the first full run with `--cov-report=html`, the scan reported 20 "Hex High Entropy String" findings in `reports/coverage_html/status.json`. These are coverage.py file fingerprints, not secrets. On the next run, the saved failing pytest output and `junit.xml` quoted the scanner's `hashed_secret` lines, so they were flagged too. Evidence: `reports/defects/secret_scan_D-04_failing_pytest_run.txt`. | Generated output folders were not excluded from the tree scan. | Excluded `coverage_html` in `scripts/scan_secrets.py` and git-ignored `reports/coverage_html/`. The failing-run output keeps the `secret_scan*` prefix the scanner already skips, because it contains scanner output. First committed in 8b53916 and 12d7722. | Pass (see `reports/pytest_full_output.txt`). |

## Test-writing mistakes (not product defects, listed for honesty)
These were wrong expectations in tests written by Claude Code. They were fixed in the test, not the product. No assertion that checks a requirement was weakened.

| Test | Wrong expectation | Correction |
|---|---|---|
| TC-08 | Expected records {1, 12} for "water supply". | Record 12 does not contain "supply", and record 8 is visible. The correct set is {1, 8}. |
| TC-15 | Expected an "Exact match" for "clean drinking water for towns". | Under AND, no record contains all five words, which is the documented baseline behaviour. Changed the query to "clean water". The AI-label assertion is unchanged. |
| TC-35 | "No % anywhere in the page". | That also matched URL encoding (`%3D`). The check is now for a number followed by `%` in visible text. |
| TC-37 | Assumed at least 4 pending candidates with a low threshold of 0.01. | The fake provider gave 3. The setup now uses a wider medium band. All four actions are still asserted. |
| TC-10b (real model) | Searched right after `build_services` without `warm_up()`. The model load (about 0.7 s) fell inside the 700 ms budget, so the search fell back with `timeout` (total 710 ms; `reports/pytest_full_output_first_run.txt`). | The web app, CLI and every script call `warm_up()` before serving, so this was a test omission. The test now warms up first, like the real entry points. Lesson for the report: a cold model would always time out on the first query. |
