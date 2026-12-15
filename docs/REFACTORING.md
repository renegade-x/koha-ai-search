# Refactoring: SearchAdapter.search split into named stages

**Why this was a real candidate:** the first draft of `SearchAdapter.search` (`src/kohasearch/search/adapter.py`) grew as each requirement was added (validation, lexical, semantic with timeout, fusion, visibility, uncertainty rule, storage, paging, audit). It was not planted. Before refactoring it was measured with radon:

| Metric | Before | After |
|---|---|---|
| Cyclomatic complexity of `search()` (radon cc) | **F (59)** | **B (10)** |
| Lines in `search()` | 242 | about 60 |
| Highest complexity of any method in the file | 59 | 10 |

Evidence:
- `reports/radon_adapter_before_refactor.txt` and `reports/radon_adapter_after_refactor.txt`.
- Full code before and after: `docs/refactoring/adapter_before.py.txt` and `docs/refactoring/adapter_after.py.txt`.

Commits: before `4ebc6df`, after `fcbeec4` (`git diff 4ebc6df fcbeec4 -- src/kohasearch/search/adapter.py`). The refactoring was done on 12 Dec 2026 before the repository had commits; the saved before and after versions were committed in order on 15 Dec 2026.

## What changed
`search()` now reads as the list of stages. Each stage is a method with one job:

```python
request, clean_query = timer.run("validate_ms", self._validate, raw, run_id)
lexical_ids = timer.run("lexical_ms", self._lexical_stage, method, clean_query)
outcome = timer.run("semantic_ms", self._semantic_stage, method, clean_query)
fused = timer.run("fusion_ms", self.fusion.fuse, lexical_ids, semantic_ids)
fused, visibility, flags = timer.run("visibility_ms", self._visibility_stage, ...)
shown, to_store, pending = timer.run("rules_ms", self._display_stage, ...)
candidate_ids = timer.run("store_ms", self._store_stage, ...)
items = self._page(shown, request.page, candidate_ids)
self._audit_stage(result, qhash, outcome, len(shown))
```

- **Timing:** `_StageTimer` replaced eight copies of `stage = time.perf_counter(); ...; latency[...] = round(...)`.
- **Display rule:** `_display_stage` + `_action` replaced a nested if/elif chain over method × action. A `_LABELS` table maps the action to its label.
- **Tuples:** a small frozen dataclass `_Shown` replaced an anonymous 4-tuple `(item, label, band, sim)`.
- **Dead code removed:** the old draft had a branch `elif method in ("A","B") and request.standard_only: outcome.reason = None` that did nothing, and an unused `REASON_STANDARD_ONLY` path. In both, the method had already been switched to A.
- **Error handling:** `ProviderError` and `StaleIndexError` are now handled in one `except` clause.
- **Model version:** now travels inside `SemanticOutcome` instead of a separate local variable.

## Behaviour check
- **Before:** the last full non-real-model run before the refactor gave 66 passed, 3 skipped. The 3 tests needed the mini fixture, which did not exist yet.
- **Right after, with no test changes:** `pytest -m "not real_model"` gave 69 passed, 1 failed. The failure was TC-33, an unrelated secret-scan finding in the local `.env` (D-03).
- **Final full suite, including the real-model tests:** 75 passed. One more test was added later for D-05, so the current reports show 76.

External behaviour (result fields, audit fields, stored rows) is unchanged. One deliberate difference: titles are now read only for the displayed page instead of for every fused record.

## What improved
- **Readability:** the orchestration fits on one screen.
- **Testability:** each stage can be read and reasoned about alone.
- **Change impact:** the R10 timeout example from A1 now touches only `_semantic_stage`.
- **Cohesion:** each method does one thing.

## Remaining hotspots (not refactored, from `reports/radon_cc.txt`)
| Function | radon CC | Note |
|---|---|---|
| `evaluation/harness.py::compute_metrics` | E (33) | Next candidate: split it into a per-method aggregation function and a per-group aggregation function. |
| `rules/validation.py::validate_search_request` | C (20) | One branch per field. Could become a table of field validators. |
| `rules/visibility.py::visibility_reason` | C (14) | Mirrors the rule order on purpose; kept readable. |
| `ai/provider.py::validate_embeddings`, `evaluation/harness.py::write_errors_sample` | C (11) | Acceptable. |

Average complexity over the 218 blocks in `src/` is A (3.08).
