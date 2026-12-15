# Test plan

## Scope and levels
| Level | Folder | Marker | What it covers |
|---|---|---|---|
| Unit (UT) | `tests/unit/` | `ut` | Validation, sanitising, fusion, lexical baselines, visibility, PrivacyGuard, display rule, hashing, retention, config, import boundaries |
| Integration (IT) | `tests/integration/` | `it` | Adapter with fake provider, rules, sidecar store, audit, review queue |
| Failure injection (FI) | `tests/failure/` | `fi` | Provider unavailable, slow, malformed, wrong credentials, partial input, AI output that breaks a rule |
| AI behaviour | `tests/ai/` | `ai` | Consistency, sensitivity, boundary/rare input, threshold edge, not enough data |
| Non-functional (NF) | `tests/nonfunctional/` | `nf` | Latency, concurrency, secret scan, access control |
| System / UI (ST) | `tests/system/` | `st` | Flask pages S1–S7 through the test client |
| Evaluation harness | `tests/eval/` | `eval` | Metric formulas on a synthetic fixture, same-set runs, refusal without qrels, reproducibility |

Tests marked `real_model` load `all-MiniLM-L6-v2` or `paraphrase-MiniLM-L3-v2` from the local Hugging Face cache. They are skipped from `python scripts/tasks.py test` and included in `test-all`.

## Test data
- `tests/conftest.py::TINY_RECORDS`: 12 hand-written synthetic records built into a temporary SQLite catalog for each test. It includes a suppressed record, a withdrawn-only record, a branch-only record and a private note.
- `tests/fixtures/mini_catalog.sqlite`: 200 records from the real build (all 40 synthetic test markers + 160 sampled). Used for the latency, concurrency and real-model tests.
- `tests/fixtures/synthetic_qrels_TEST_ONLY.csv` and `queries_TEST_ONLY.csv`: **invented test fixtures used only to check metric formulas. Never used for reporting.**
- `FakeEmbeddingProvider` (`ai/providers/fake.py`): deterministic hashed bag-of-words vectors, with modes ok, slow, timeout, malformed, error, unavailable and auth.

## Lecturer test cases → tests
| TC | Requirement | Test function(s) | Expected result |
|---|---|---|---|
| TC-01 | REQ-01 | `test_tc_01_valid_input_is_accepted` | Normalised SearchRequest |
| TC-02 | REQ-01 | `test_tc_02_missing_required_field_is_rejected` | ValidationError naming `query`; provider not called |
| TC-03 | REQ-01 | `test_tc_03_wrong_data_type_is_rejected` | ValidationError for each bad `page` value |
| TC-04 | REQ-01 | `test_tc_04_out_of_range_value_is_rejected_and_boundaries_accepted` | page 1 and max accepted; 0 and max+1 rejected; 256/257 chars |
| TC-05 | REQ-02 | `test_tc_05_unsafe_or_oversized_input_is_sanitised` | Markup and control characters removed; nothing unsafe in the audit log |
| TC-06 | REQ-03 | `test_tc_06_rules_give_same_output_for_same_input` | Identical visible ids and drop reasons over repeated runs |
| TC-07 | REQ-03 | `test_tc_07_ai_output_breaking_rule_is_blocked` | Suppressed, withdrawn-only and branch-limited ids never shown |
| TC-08 | REQ-04 | `test_tc_08_core_workflow_runs_without_the_ai_component` | AI off: method A results, provider never called |
| TC-09 | REQ-05 | `test_tc_09_adapter_returns_standard_result_object` | SearchResult with the documented fields |
| TC-10 | REQ-06 | `test_tc_10_provider_can_be_swapped_by_configuration_only`, `test_tc_10b_real_provider_swap_sbert_local_to_sbert_alt` | Swap through config; stale index refused until rebuild |
| TC-11 | REQ-05 | `test_tc_11_malformed_model_response_is_handled` (4 kinds) | Fallback with `malformed_response` |
| TC-12 | REQ-07 | `test_tc_12_high_confidence_result_is_accepted_automatically` | Shown as "AI related (tentative)" |
| TC-13 | REQ-07 | `test_tc_13_low_confidence_result_goes_to_human_review` | Medium band goes to Pending Review, not shown |
| TC-14 | REQ-08 | `test_tc_14_timeout_triggers_the_fallback` | Fallback `timeout` within budget |
| TC-15 | REQ-09 | `test_tc_15_complete_operation_from_input_to_final_result` | UI: S1 → S3 with exact and AI labels |
| TC-16 | REQ-10 | `test_tc_16_ai_result_is_stored_with_its_metadata` | SearchCandidate has similarity, band, source; SearchRun has model_version |
| TC-17 | REQ-11 | `test_tc_17_logging_is_complete_and_safe` | Audit has hash, counts, latency, model; no raw query, key or reviewer |
| TC-18 | REQ-12 | `test_tc_18_human_review_decision_is_saved_as_feedback` | ReviewDecision with reviewer, time, note |
| TC-19 | REQ-04 | `test_tc_19_existing_records_unchanged_by_ai_processing` | Catalog fingerprint unchanged |
| TC-20 | REQ-13 | `test_tc_20_model_unavailable_falls_back` | Standard results plus notice |
| TC-21 | REQ-13 | `test_tc_21_response_exceeds_allowed_latency` | Timeout fallback |
| TC-22 | REQ-01 | `test_tc_22_incomplete_input_reaching_service_layer_is_rejected` | ValidationError at the adapter, provider not called |
| TC-23 | REQ-03 | `test_tc_23_output_violating_rule_is_blocked`, `test_tc_23b_...` | Dropped with a reason; flag `ai_output_blocked_by_rule` |
| TC-24 | REQ-14 | `test_tc_24_sensitive_data_is_removed_before_external_call` | Private fields stripped before the provider; field names logged |
| TC-25 | REQ-13 | `test_tc_25_invalid_credentials_are_handled_without_leaking_the_key` | Fallback `auth_error`; the key never appears in logs |
| TC-26 | REQ-15 | `test_tc_26_...`, `test_tc_26b_consistency_real_model` | Identical ranking in all repeated runs |
| TC-27 | REQ-15 | `test_tc_27_...`, `test_tc_27b_sensitivity_real_model` | Top-10 overlap within the stated range (values recorded in JUnit properties) |
| TC-28 | REQ-15 | `test_tc_28_...`, `test_tc_28b_...` | No crash; valid result or validation error |
| TC-29 | REQ-07 | `test_tc_29_confidence_exactly_at_threshold` | `>=` accepts at the exact threshold |
| TC-30 | REQ-16 | `test_tc_30_not_enough_data_for_the_ai_feature` | Empty index: standard method; no-hit query: S7 empty state |
| TC-31 | REQ-17 | `test_tc_31_response_time_target`, `test_tc_31b_response_time_real_model` | p95 ≤ 2.0 s (measured values in JUnit properties) |
| TC-32 | REQ-17 | `test_tc_32_concurrent_users` (ok and slow) | No lost or mixed results; unique run ids |
| TC-33 | REQ-18 | `test_tc_33_no_secrets_in_the_repository` | detect-secrets finds 0; `.env` is git-ignored |
| TC-34 | REQ-18 | `test_tc_34_access_control` | Review and AI log need a reviewer; denials audited |
| TC-35 | REQ-19 | `test_tc_35_ai_results_are_clearly_labelled` | Labels present; no raw score or percentage shown |
| TC-36 | REQ-19 | `test_tc_36_error_and_fallback_state_is_shown` | S6 fallback notice |
| TC-37 | REQ-19 | `test_tc_37_user_can_accept_edit_reject_or_regenerate` | All four actions stored |
| TC-38 | REQ-20 | `test_tc_38_baseline_and_ai_run_on_the_same_test_set`, `test_tc_38b_relevance_metrics_refused_without_qrels` | Same query set for all methods; metrics refused without labels |
| TC-39 | REQ-20 | `test_tc_39_evaluation_is_reproducible` | Identical metrics.json (minus timings) over two runs |

## How results are reported
1. Run the full suite:
   `python -m pytest --junitxml=reports/junit.xml --cov=src/kohasearch/rules --cov=src/kohasearch/search --cov=src/kohasearch/sidecar --cov=src/kohasearch/ai`
2. Then run `python scripts/make_test_report.py reports/junit.xml`. It writes:
   - `reports/test_report.md`
   - `reports/test_summary.csv`
   - the `actual_result` and `status` columns of `docs/TRACEABILITY.csv`

These outcomes come from the JUnit file only. Nothing is typed in by hand.

## Not covered (stated honestly)
- **Relevance (R07):** Recall@10 and nDCG@10 need human labels. The harness refuses them until `data/eval/qrels.csv` exists.
- **30-day pilot availability (R09):** cannot be measured in a prototype.
- **Monthly librarian review (R12):** this is a process. Only the review tooling is tested.
- **Real Koha staff authentication:** replaced by a documented stub.
