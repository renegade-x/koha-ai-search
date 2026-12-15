# Test fixtures

| File | What it is | Used for reporting? |
|---|---|---|
| `mini_catalog.sqlite` | 200 records copied from the built catalog (Open Library text, synthetic holdings), including every test-marker record. Rebuilt by `scripts/build_catalog.py`. | No |
| `mini_test_markers.json` | Ids of the synthetic test records (suppressed, withdrawn-only, branch-only, private note). | No |
| `synthetic_qrels_TEST_ONLY.csv` | **Synthetic relevance labels written by hand for the 12-record tiny test catalog in `tests/conftest.py`.** They exist only to unit test the metric functions and the harness (TC-38, TC-39). | **Never.** These are not judgments of real queries and must never be used for any reported result. |
| `queries_TEST_ONLY.csv` | Four synthetic queries (T01 to T04) for the tiny catalog. | **Never.** |

Real evaluation labels will live in `data/eval/qrels.csv`, produced by the two human judges.
