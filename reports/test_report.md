# Test report (generated from JUnit XML, do not edit by hand)

Source: `reports/junit.xml`

| TC | Status | Test functions (outcome) | Measured values / notes |
|---|---|---|---|
| TC-01 | Pass | test_tc_01_valid_input_is_accepted (Pass) |  |
| TC-02 | Pass | test_tc_02_missing_required_field_is_rejected (Pass) |  |
| TC-03 | Pass | test_tc_03_wrong_data_type_is_rejected (Pass) |  |
| TC-04 | Pass | test_tc_04_out_of_range_value_is_rejected_and_boundaries_accepted (Pass) |  |
| TC-05 | Pass | test_tc_05_unsafe_or_oversized_input_is_sanitised (Pass) |  |
| TC-06 | Pass | test_tc_06_rules_give_same_output_for_same_input (Pass) |  |
| TC-07 | Pass | test_tc_07_ai_output_breaking_rule_is_blocked (Pass) |  |
| TC-08 | Pass | test_tc_08_core_workflow_runs_without_the_ai_component (Pass) |  |
| TC-09 | Pass | test_tc_09_adapter_returns_standard_result_object (Pass) |  |
| TC-10 | Pass | test_tc_10_provider_can_be_swapped_by_configuration_only (Pass)<br>test_tc_10b_real_provider_swap_sbert_local_to_sbert_alt (Pass) |  |
| TC-11 | Pass | test_tc_11_malformed_model_response_is_handled[empty] (Pass)<br>test_tc_11_malformed_model_response_is_handled[not_a_list] (Pass)<br>test_tc_11_malformed_model_response_is_handled[nan] (Pass)<br>test_tc_11_malformed_model_response_is_handled[wrong_dimension] (Pass)<br>test_tc_11_malformed_model_response_is_handled[strings] (Pass)<br>test_tc_11_malformed_model_response_is_handled[wrong_count] (Pass) |  |
| TC-12 | Pass | test_tc_12_high_confidence_result_is_accepted_automatically (Pass) |  |
| TC-13 | Pass | test_tc_13_low_confidence_result_goes_to_human_review (Pass) |  |
| TC-14 | Pass | test_tc_14_timeout_triggers_the_fallback (Pass) |  |
| TC-15 | Pass | test_tc_15_complete_operation_from_input_to_final_result (Pass) |  |
| TC-16 | Pass | test_tc_16_ai_result_is_stored_with_its_metadata (Pass) |  |
| TC-17 | Pass | test_tc_17_logging_is_complete_and_safe (Pass) |  |
| TC-18 | Pass | test_tc_18_human_review_decision_is_saved_as_feedback (Pass) |  |
| TC-19 | Pass | test_tc_19_existing_records_unchanged_by_ai_processing (Pass) |  |
| TC-20 | Pass | test_tc_20_model_unavailable_falls_back (Pass) |  |
| TC-21 | Pass | test_tc_21_response_exceeds_allowed_latency (Pass) |  |
| TC-22 | Pass | test_tc_22_incomplete_input_reaching_service_layer_is_rejected[partial0] (Pass)<br>test_tc_22_incomplete_input_reaching_service_layer_is_rejected[partial1] (Pass)<br>test_tc_22_incomplete_input_reaching_service_layer_is_rejected[partial2] (Pass)<br>test_tc_22_incomplete_input_reaching_service_layer_is_rejected[partial3] (Pass)<br>test_tc_22_incomplete_input_reaching_service_layer_is_rejected[partial4] (Pass)<br>test_tc_22_incomplete_input_reaching_service_layer_is_rejected[not-a-mapping] (Pass) |  |
| TC-23 | Pass | test_tc_23_output_violating_rule_is_blocked[hits0-malformed_response] (Pass)<br>test_tc_23_output_violating_rule_is_blocked[hits1-malformed_response] (Pass)<br>test_tc_23_output_violating_rule_is_blocked[hits2-malformed_response] (Pass)<br>test_tc_23b_suppressed_or_unknown_id_from_ai_is_blocked_and_flagged (Pass) |  |
| TC-24 | Pass | test_tc_24_sensitive_data_is_removed_before_external_call (Pass) |  |
| TC-25 | Pass | test_tc_25_invalid_credentials_are_handled_without_leaking_the_key (Pass) |  |
| TC-26 | Pass | test_tc_26_consistency_across_repeated_runs (Pass)<br>test_tc_26b_consistency_real_model (Pass) | distinct_outputs_of_10_runs=1<br>distinct_outputs_of_10_runs=1 |
| TC-27 | Pass | test_tc_27_sensitivity_to_small_input_changes (Pass)<br>test_tc_27b_sensitivity_real_model (Pass) | jaccard_top10_spacing=1.0, jaccard_top10_case=1.0, jaccard_top10_typo=1.0, jaccard_top10_word_order=1.0<br>jaccard_top10_spacing=1.0, jaccard_top10_case=1.0, jaccard_top10_typo=0.818, jaccard_top10_word_order=0.667 |
| TC-28 | Pass | test_tc_28_boundary_and_rare_inputs (Pass)<br>test_tc_28b_boundary_and_rare_inputs_real_model (Pass) | statuses=empty,empty,empty,ok,ok,ok<br>statuses=ok,empty,empty,empty,empty,ok |
| TC-29 | Pass | test_tc_29_confidence_exactly_at_threshold (Pass) |  |
| TC-30 | Pass | test_tc_30_not_enough_data_for_the_ai_feature (Pass) |  |
| TC-31 | Pass | test_tc_31_response_time_target (Pass)<br>test_tc_31b_response_time_real_model (Pass) | p50_ms=8.511, p95_ms=12.66, provider=fake<br>cold_start_ms=12.4, p50_ms=20.205, p95_ms=26.816, fallbacks=0 |
| TC-32 | Pass | test_tc_32_concurrent_users[ok] (Pass)<br>test_tc_32_concurrent_users[slow] (Pass) | mode=ok, requests=100, p95_ms=103.763, errors=0<br>mode=slow, requests=100, p95_ms=238.775, errors=0 |
| TC-33 | Pass | test_tc_33_no_secrets_in_the_repository (Pass) |  |
| TC-34 | Pass | test_tc_34_access_control (Pass) |  |
| TC-35 | Pass | test_tc_35_ai_results_are_clearly_labelled (Pass) |  |
| TC-36 | Pass | test_tc_36_error_and_fallback_state_is_shown (Pass) |  |
| TC-37 | Pass | test_tc_37_user_can_accept_edit_reject_or_regenerate (Pass) |  |
| TC-38 | Pass | test_tc_38_baseline_and_ai_run_on_the_same_test_set (Pass)<br>test_tc_38b_relevance_metrics_refused_without_qrels (Pass) |  |
| TC-39 | Pass | test_tc_39_evaluation_is_reproducible (Pass) |  |

## Execution summary

| Group | Total | Passed | Failed | Blocked | Not run |
|---|---|---|---|---|---|
| A: Input validation | 5 | 5 | 0 | 0 | 0 |
| B: Business rules | 3 | 3 | 0 | 0 | 0 |
| C: AI component and adapter | 6 | 6 | 0 | 0 | 0 |
| D: Integration and data | 5 | 5 | 0 | 0 | 0 |
| E: Failure injection | 6 | 6 | 0 | 0 | 0 |
| F: AI-specific behavior | 5 | 5 | 0 | 0 | 0 |
| G: Non-functional and security | 4 | 4 | 0 | 0 | 0 |
| H: User interface | 3 | 3 | 0 | 0 | 0 |
| I: Evaluation harness | 2 | 2 | 0 | 0 | 0 |
| Total | 39 | 39 | 0 | 0 | 0 |
