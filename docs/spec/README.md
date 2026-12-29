# Rules and executable evidence

Use this catalogue to find the specific test behind a claim. Each section names the experiment in which its rules apply. The [test guide](../testing.md) explains how to run the contracts. The [security policy](../../SECURITY.md) describes the assumptions.

From the repository root, use Python 3.12 with the standard library.

```sh
python -B tools/check_rules.py --uncovered
python -B tools/check_rules.py --rule PAY-40
python -B tools/check_rules.py --json
python -B -m unittest discover -s tools -p test_check_rules.py
```

The first command reports linked rules, distinct checks and declared gaps. The second prints the source locations for one rule. The third emits the full index for other tools. The last tests the checker itself.

A link establishes that a check exists. Read its assertions and check the test results before drawing conclusions. Several rules can share a replay. Line coverage, formal proofs and independent reviews answer different questions.

- [Keccak checkpoints](#keccak-checkpoints)
- [Demo checks](#demo-checks)
- [Hash-based signing and rotation](#hash-based-signing-and-rotation)
- [Native finality](#native-finality)
- [Native checkpoint rewards](#native-checkpoint-rewards)
- [Applications and transactions](#applications-and-transactions)
- [Stateful contract models](#stateful-contract-models)
- [Earlier decision replay](#earlier-decision-replay)
- [Earlier symbolic checks](#earlier-symbolic-checks)
- [Open qualification gaps](#open-qualification-gaps)
- [Maintaining the catalogue](#maintaining-the-catalogue)

## Keccak checkpoints

The [local replay](../../research/indexed/README.md) uses signed synthetic evidence and fixed proof packets for 4,096 seats. It assumes native finality at height 264, valid role enrollment and enough honest voters executing the target state. The tests cover heights 288, 296 and 304 in selected sequences.

| ID | Requirement | Evidence |
| --- | --- | --- |
| KCK-1 | Preparation must leave the published checkpoint and update count unchanged. | `research/indexed/replay.py::replay` |
| KCK-2 | Confirmation before preparation and a second preparation must fail. | `research/indexed/replay.py::replay` |
| KCK-3 | A changed proof at height 304 must fail without publishing. | `research/indexed/replay.py::replay` |
| KCK-4 | A different sender can confirm. The published root and final record must match the selected fixture. | `research/indexed/replay.py::replay` |
| KCK-5 | Repeating a successful confirmation must fail and preserve the accepted value. | `research/indexed/replay.py::replay` |
| KCK-6 | Installation and each two-call delivery must match their separate gas budgets on the pinned build. | `research/indexed/replay.py::replay` |

### Seeded state transitions

The [state machine](../../research/indexed/state_machine.py) compares the real local verifier against its own model as different senders take turns.

| ID | Requirement | Evidence |
| --- | --- | --- |
| KCK-7 | At each step, match the accepted record, pending candidates, publication times, depth and roster commitments to the model. | `research/indexed/state_machine.py::check_state` |
| KCK-8 | Reject changed reports, empty proofs and stale submissions without publishing a checkpoint. | `research/indexed/state_machine.py::campaign` |
| KCK-9 | Reject confirmation one second before eligibility. Allow it at the boundary. | `research/indexed/state_machine.py::campaign` |
| KCK-10 | If two valid candidates compete at one parent, only the winning update can advance that parent. | `research/indexed/state_machine.py::campaign` |
| KCK-11 | A combined confirmation and read against the wrong root must roll back both state and logs. | `research/indexed/state_machine.py::campaign` |
| KCK-12 | Successful preparation and confirmation must emit the expected topics and event data. | `research/indexed/state_machine.py::campaign` `research/indexed/state_machine.py::event` |
| KCK-13 | The verifier must return the expected rejection code for premature confirmation. | `research/indexed/state_machine.py::campaign` `research/indexed/state_machine.py::expect_error` |
| KCK-14 | Read historical and latest state separately. A failed atomic read must leave publication unchanged. | `research/indexed/read_paths.py::run` |
| KCK-15 | Open both native roots with a matching weight table and reject a path taken from the wrong height. | `research/indexed/test_read_paths.py::OpeningFixtureTest.test_openings_at_both_native_heights` `research/indexed/test_read_paths.py::OpeningFixtureTest.test_native_table_and_atomic_calldata_match_each_route` `research/indexed/test_read_paths.py::OpeningFixtureTest.test_another_height_cannot_replace_the_pinned_opening` |
| KCK-16 | Keep nested branches separate, exclude constructor activity and reject incomplete traces. | `research/indexed/test_trace_runtime.py::CoverageTest.test_nested_branch_taken_and_fallthrough_stay_separate` `research/indexed/test_trace_runtime.py::CoverageTest.test_page_creation_is_not_verifier_runtime` `research/indexed/test_trace_runtime.py::CoverageTest.test_incomplete_or_unmatched_traces_abort` |
| KCK-17 | Check trace status, call tree, gas and parent-state context before accepting instruction hits. | `research/indexed/test_trace_runtime.py::CoverageTest.test_replay_drift_never_counts_as_coverage` `research/indexed/test_trace_runtime.py::CoverageTest.test_mined_replay_uses_parent_state_and_actual_call_tree` `research/indexed/test_trace_runtime.py::CoverageTest.test_tracer_failure_cannot_pass_as_a_refused_read` |
| KCK-18 | Bind the trace to the deployed runtime and check the Keccak ABI constants and length errors. | `research/indexed/test_trace_runtime.py::CoverageTest.test_report_is_sorted_and_bound_to_deployed_code` `research/indexed/test_trace_runtime.py::CoverageTest.test_keccak_calls_use_exact_format_lengths_and_custom_error` |
| KCK-19 | Count opcodes once, include unvisited modules and keep both outcomes of conditional jumps. | `research/indexed/test_source_coverage.py::RuntimeTests.test_push_width_inherited_rows_utf8_generated_and_unmapped` `research/indexed/test_source_coverage.py::RuntimeTests.test_counts_both_successors_once_across_replays` `research/indexed/test_source_coverage.py::RuntimeTests.test_unvisited_module_stays_in_denominator` |
| KCK-20 | Reject instruction offsets inside data and jumps without corresponding executed endpoints. | `research/indexed/test_source_coverage.py::RuntimeTests.test_pc_must_be_instruction_and_inside_executable_region` `research/indexed/test_source_coverage.py::RuntimeTests.test_missing_jump_invalid_target_or_unseen_endpoint` |
| KCK-21 | Validate byte offsets, the end of executable code and every declared immutable replacement. | `research/indexed/test_source_coverage.py::RuntimeTests.test_source_file_must_exist_and_spans_must_fit_bytes` `research/indexed/test_source_coverage.py::RuntimeTests.test_source_map_must_end_at_separator_or_end_of_code` `research/indexed/test_source_coverage.py::RuntimeTests.test_only_consistent_immutable_replacements` |
| KCK-22 | Require all eight modules. Preserve the covered conditional outcomes and fixed denominators for each runtime. | `research/indexed/test_source_coverage.py::RuntimeTests.test_reports_require_complete_profile` `research/indexed/test_source_coverage.py::RuntimeTests.test_floors_are_per_module_with_fixed_denominators_and_runtime` |
| KCK-23 | Confine the connection to one chain. Permit a fresh readiness check and never repeat a failed submission. | `research/indexed/test_replay_local.py::LocalTests.test_connection_lives_for_one_chain_including_rpc_errors` `research/indexed/test_replay_local.py::LocalTests.test_readiness_can_reconnect` `research/indexed/test_replay_local.py::LocalTests.test_failed_submission_does_not_retry` |
| KCK-24 | Reuse publications when possible. Never skip a required root or count a skipped root as published. | `research/indexed/test_plan.py::PlanTests.test_skipping_only_when_the_intermediate_root_is_optional` `research/indexed/test_plan.py::PlanTests.test_reuse_and_superseded_history` |
| KCK-25 | Charge only remaining steps on the same recorded path. Reject inconsistent prices. | `research/indexed/test_plan.py::PlanTests.test_full_prefix_selects_the_actual_price` `research/indexed/test_plan.py::PlanTests.test_inconsistent_price_on_the_same_packet_stops_planning` |
| KCK-26 | Decline unsupported gaps and impossible age limits. | `research/indexed/test_plan.py::PlanTests.test_no_invented_gap_or_impossible_clock` |
| KCK-27 | Check the deployed settings and preview each staged proof without publishing. Reject a wrong stage pin. | `research/indexed/read_paths.py::installation` `research/indexed/read_paths.py::preview_args` `research/indexed/read_paths.py::run` `research/indexed/test_read_paths.py::OpeningFixtureTest.test_native_table_and_atomic_calldata_match_each_route` |
| KCK-28 | Require the exact module error for an invalid field or incomplete proof section. | `research/indexed/conformance.py::check_previews` `research/indexed/conformance.py::check_origin` `research/indexed/test_conformance.py::FormatTests.test_fixed_sections_and_error_counts` `research/indexed/test_conformance.py::FormatTests.test_matching_error_from_wrong_contract_is_insufficient` |
| KCK-29 | Keep roster, weights and the predecessor tied to the preparation packet. | `research/indexed/conformance.py::check_preparation` `research/indexed/test_conformance.py::FormatTests.test_preparation_vectors_retain_distinct_abi_calls` |
| KCK-30 | Match the gate’s three module calls directly. Confirm local decoder refusals. | `research/indexed/conformance.py::replay_modules` `research/indexed/test_conformance.py::FormatTests.test_decoder_requires_local_explicit_revert` |
| KCK-31 | Keep the requested key, root and publication policy fixed across archives. | `research/indexed/archive.py::lookup` `research/indexed/test_archive.py::ArchiveTests.test_full_request_pinned_across_mirrors` `research/indexed/test_archive.py::ArchiveTests.test_policy_refusals_avoid_archive_lookup` |
| KCK-32 | Distinguish proven absence from outages and invalid replies. | `research/indexed/archive.py::exercise` `research/indexed/test_archive.py::ArchiveTests.test_no_response_cannot_prove_absence` `research/indexed/test_archive.py::ArchiveTests.test_authenticated_absence_returns_empty_bytes` `research/indexed/test_archive.py::ArchiveTests.test_malformed_reply_cannot_prove_absence` |
| KCK-33 | Stop on a replaced destination block or an unexpected provider error. | `research/indexed/test_archive.py::ArchiveTests.test_unknown_rpc_failure_does_not_switch_providers` `research/indexed/test_archive.py::ArchiveTests.test_replaced_block_discards_successful_opening` |
| KCK-34 | Check page contents, placement and install events. Reject duplicate pages. | `research/indexed/conformance.py::install_page` |
| KCK-35 | Preview leaves no opening behind. Preparation records its exact ID once. | `research/indexed/conformance.py::check_record` |
| KCK-36 | Require identical byte counts from default and explicit terminal configurations. | `research/indexed/conformance.py::check_terminal` |
| KCK-37 | Compare the full roster input with its preview. | `research/indexed/conformance.py::check_roster` |
| KCK-38 | Bind the native reader trailer to the preview. | `research/indexed/conformance.py::check_reader` |
| KCK-39 | Require local ABI refusals and the expected errors for packed Keccak groups. | `research/indexed/conformance.py::check_offsets` `research/indexed/conformance.py::check_gkr_format` |
| KCK-40 | Distinguish a valid absence from a malformed state path. | `research/indexed/read_paths.py::check_opening_formats` |

## Demo checks

These [command tests](../../tools/test_bridge_demo.py) use controlled subprocess results. Run the paid trial for real local transactions.

| ID | Requirement | Evidence |
| --- | --- | --- |
| UI-1 | The prerequisite check must detect bad fixture bytes without starting a trial. | `tools/test_bridge_demo.py::BridgeDemoTest.test_preflight_only` |
| UI-2 | Reject missing, reordered, duplicate or changed verifier results. | `tools/test_bridge_demo.py::BridgeDemoTest.test_verifier_routes` |
| UI-3 | A valid payment report must pass through the expected local command. | `tools/test_bridge_demo.py::BridgeDemoTest.test_payment_reconciliation` |
| UI-4 | Reject a changed statement format, gas total or missing outcomes. | `tools/test_bridge_demo.py::BridgeDemoTest.test_untrusted_payment_output` |
| UI-5 | A failed child or malformed result cannot produce a success report. | `tools/test_bridge_demo.py::BridgeDemoTest.test_subprocess_failure` |
| UI-6 | Refuse an external endpoint before execution. | `tools/test_bridge_demo.py::BridgeDemoTest.test_no_external_rpc` |
| UI-7 | Check gas, payment and reserve balance for each delivery outcome. | `tools/test_bridge_demo.py::BridgeDemoTest.test_delivery_states_are_independent` |

## Hash-based signing and rotation

The [duty](../../test/r19/shs/NativeDuty.t.sol) tests check signing assignments. The [registration](../../test/r19/shs/Registered.t.sol) and [rotation](../../test/r19/shs/RotationRelay.t.sol) trials exercise changes of authority. These tests do not turn the prior anchor in the Keccak replay into a live trust source.

| ID | Requirement | Evidence |
| --- | --- | --- |
| SHS-1 | The physical signing leaf must match the assigned duty index. | `NativeShsTest.testExpectedLeafMustMatchNativeDuty` `NativeDutyTest.testIndexNeedsThePinnedDayAndExactAssignment` |
| SHS-2 | A key cannot serve two roles. The signature must match the expected key and message. | `NativeDutyTest.testRejectAssignmentToTwoRoles` `NativeShsTest.testSignatureMustMatchExpectedKeyAndMessage` |
| SHS-3 | Use only the assigned slots, including the first and excluding the end. | `NativeDutyTest.testRangeFitsLeafAndLastSlot` `NativeDutyTest.testNoLeafBeforeWindowOrAtExclusiveEnd` |
| SHS-4 | The old finalized root must bind the new roster and enrollment. | `RegisteredTest.testOldFinalizedRootCarriesEnrollmentAndRoster` `RegisteredTest.testRegistrationCannotBeOmittedOrReplacedByAPin` |
| SHS-5 | Changing the enrolled roles, opening heads or grant lifetime must fail. | `RegisteredTest.testRegisteredRolesHeadsAndLifetimeMustMatch` |
| SHS-6 | An invalid signature must roll back the transition. | `RegisteredTest.testInvalidSignatureRollsBackTheWholeTransition` |
| SHS-7 | A replacement relay can continue when a participant misses a duty and enough weight remains. | `RegisteredTest.testNativeTransitionWithMissingParticipantAndRelayFailover` |
| SHS-8 | A new list cannot change prior-day weights or displace an installed same-day list. | `RotationDutiesTest.testRemovedSeatAndChangedWeightDoNotRewritePriorDay` `RotationRosterTest.testOtherListForSameDayCannotDisplaceOriginal` |
| SHS-9 | A carried vote uses its old assignment even when the proposal and randomness keys have rotated. | `RotationDutiesTest.testOldVoteCrossesIntoBlockWithNewProposalAndRandaoKeys` `RotationRelayTest.testBothDaysAndOldVoteInNewBlock` |

## Native finality

These [epoch tests](../../test/r19/native/NativeFfg.t.sol) cover the native finality calculation. A threshold win alone does not establish finality.

| ID | Requirement | Evidence |
| --- | --- | --- |
| FFG-1 | Respect first-day weight and the strict threshold. Reject equality. | `NativeFfgTest.testFirstDayWeightAndStrictThreshold` `NativeFfgTest.testFuzzMinimumWinningWeight` |
| FFG-2 | Check both source and epoch before counting a vote. | `NativeFfgTest.testSourceAndEpochMustBothMatch` |
| FFG-3 | Apply the four finalization rules in native order using the old checkpoints. | `NativeFfgTest.testFourMasksUseOldCheckpointsInNativeOrder` |
| FFG-4 | Use the target day's weight for late votes, even across a missed boundary. | `NativeFfgTest.testMissedDayBoundaryUsesPriorRosterForLateVote` |
| FFG-5 | Rotate weights across skipped epochs and retain the actual parent checkpoint. | `NativeFfgTest.testSkippedEpochsRotateWeightsAndUseParentCheckpoint` |
| FFG-6 | An announced roster and valid opening alone cannot authorize the next roster. | `TurnRefusalTest.testAnnouncedAndOpenedRosterStillRequiresFinality` |
| FFG-7 | Compare all 21 recorded authorizations with activation and account for late votes separately. | `research/r20_native/test_boundaries.py::BoundaryTests.test_all_old_observations` |
| FFG-8 | Require more than two thirds of the weight for the old roster. | `research/r20_native/test_boundaries.py::BoundaryTests.test_strict_threshold` |
| FFG-9 | Require all three old-side observations after restoring a gapless summary. | `research/r20_native/test_boundaries.py::BoundaryTests.test_recovery_uses_only_pre_activation_evidence` |

## Native checkpoint rewards

PAY-30 checks the [cost of proving](../../research/paid_relay/proving_cost.py). PAY-33 onward cover funding, bidding, delivery and settlement in $6529. The numbering preserves references to existing rules.

| ID | Requirement | Evidence |
| --- | --- | --- |
| PAY-30 | Count dependencies only once, check fixed pages and round billing once per run. | `research/paid_relay/proving_cost.py::report` `research/paid_relay/test_proving_cost.py::ProvingCostTests.test_same_proof_across_all_four_routes` `research/paid_relay/proving_cost.py::costs` `research/paid_relay/test_proving_cost.py::ProvingCostTests.test_one_minimum_and_one_rounding_for_the_run` `research/paid_relay/test_proving_cost.py::ProvingCostTests.test_wrong_program_page` `research/paid_relay/test_proving_cost.py::ProvingCostTests.test_duplicate_missing_or_repriced_work` |
| PAY-33 | Use the Validator vectors and reset the issuance curve at each period. | `research/paid_relay/test_emissions.py::EmissionsTest.test_validator_fixtures` `research/paid_relay/test_emissions.py::EmissionsTest.test_daily_floor_and_exact_period_resets` `research/paid_relay/test_emissions.py::EmissionsTest.test_full_issuance_path_clips_the_last_day` |
| PAY-34 | Cap the reserve before the validator split. Count only paid shares and the new allocation. | `research/paid_relay/test_emissions.py::EmissionsTest.test_reserve_clips_before_halving_and_voters_take_the_remainder` `research/paid_relay/test_emissions.py::EmissionsTest.test_no_extra_issue_when_reserve_is_full_or_supply_exhausted` `research/paid_relay/test_native_market.py::NetworkTests.test_actual_issuance_and_early_settle` |
| PAY-35 | Price six deliveries in base units. Check throughput separately. | `research/paid_relay/test_emissions.py::EmissionsTest.test_price_units_and_minimum_share` `research/paid_relay/test_emissions.py::EmissionsTest.test_rounding_preserves_sub_microdollar_precision` `research/paid_relay/test_emissions.py::EmissionsTest.test_insufficient_issuance_and_throughput_are_distinct` `research/paid_relay/test_emissions.py::EmissionsTest.test_reject_invalid_amounts_and_non_integer_inputs` |
| PAY-36 | Restrict the network to one budget for each of six UTC windows. | `research/paid_relay/test_native_market.py::NetworkTests.test_six_windows_pay_once` |
| PAY-37 | Pool authenticated requests. Charge each share once and return the remainder. | `research/paid_relay/test_native_market.py::NetworkTests.test_request_payload` `research/paid_relay/test_native_market.py::NetworkTests.test_urgent_pool_without_emissions` `research/paid_relay/test_native_market.py::NetworkTests.test_schedule_covers_unselected_users` `research/paid_relay/test_native_market.py::NetworkTests.test_smallest_units_no_cross_subsidy` |
| PAY-38 | Pay the actual courier and reject unproven or late facts. | `research/paid_relay/test_native_market.py::NetworkTests.test_unregistered_replacement_courier` `research/paid_relay/test_native_market.py::NetworkTests.test_unavailable_early_and_wrong_facts` `research/paid_relay/test_native_market.py::NetworkTests.test_exclusive_deadline_and_no_precommit_credit` |
| PAY-39 | Keep unsettled work separate when a new window opens. | `research/paid_relay/test_native_market.py::NetworkTests.test_slow_finality_does_not_spend_next_reserve` `research/paid_relay/test_native_market.py::NetworkTests.test_pending_urgent_and_new_round` `research/paid_relay/test_native_market.py::NetworkTests.test_parked_publication_releases_only_free_requests` |
| PAY-40 | Limit the batch and refund it if no one bids. | `research/paid_relay/test_native_market.py::NetworkTests.test_bounded_batches_and_no_offer` |
| PAY-41 | Verify the successful receipt and storage evidence at the pinned endpoint. | `research/paid_relay/cycle.py::verify_receipt` `research/paid_relay/cycle.py::verify_storage` |
| PAY-42 | Compare both funding paths with the same Keccak verifier and a missed deadline. | `research/paid_relay/cycle.py::compare` `research/paid_relay/cycle.py::run` |
| PAY-43 | Change only the final proof step and limit the memory used by concurrent tasks. | `research/paid_relay/test_latency.py::LatencyTests.test_replace_only_the_terminal_job` `research/paid_relay/test_latency.py::LatencyTests.test_refuse_different_claim_public_input_or_stage_two` `research/paid_relay/test_latency.py::LatencyTests.test_memory_limit_serializes_independent_jobs_before_join` |
| PAY-44 | Check prices and count funded windows separately for each deployment. | `research/paid_relay/test_budget.py::BudgetTests.test_six_per_day_and_price_choice` `research/paid_relay/test_budget.py::BudgetTests.test_no_issue_and_high_gas` `research/paid_relay/test_budget.py::BudgetTests.test_window_includes_bidding_and_delivery` `research/paid_relay/budget.py::simulate` `research/paid_relay/budget.py::study` |
| PAY-45 | Publish the same state with a single receipt and keep direct publication unpaid. | `research/paid_relay/combined.py::exercise` |
| PAY-46 | Bind the local header, typed receipt and account proof to the delivery case. | `research/paid_relay/native_pair.py::header_rlp` `research/paid_relay/native_pair.py::receipt_packet` `research/paid_relay/native_pair.py::collect` |
| PAY-47 | Read a proven delivery or absence and reject mismatched evidence. | `research/paid_relay/payout_check.py::read_fact` `research/paid_relay/payout_check.py::controls` |
| PAY-48 | Reconcile each native balance and refuse a second settlement on either route. | `research/paid_relay/payout_check.py::settle` `research/paid_relay/payout_check.py::compare_files` |
| PAY-49 | Verify the synthetic Ethereum update before accepting the execution header and its contents. | `research/paid_relay/finalized.py::verify_case` `research/paid_relay/finalized.py::_controls` |
| PAY-50 | Compare affordable offers in either order. Reject an expired bid and a duplicate worker. | `research/paid_relay/settled.py::choose` `research/paid_relay/test_settled.py::SelectionTests.test_total_then_address_independent_of_input_order` `research/paid_relay/test_settled.py::SelectionTests.test_one_authenticated_offer_per_worker` `research/paid_relay/test_settled.py::SelectionTests.test_exclusive_expiry_and_exact_budget` |
| PAY-51 | Settle five separate histories from one day's allocation or user deposits. | `research/paid_relay/settled.py::run_case` `research/paid_relay/finalized.py::check_rows` |
| PAY-52 | Count both transaction floors when pricing a checkpoint. | `research/paid_relay/test_settled.py::SelectionTests.test_gas_floor_includes_preparation_and_confirmation` |
| PAY-53 | Start only the selected worker once. | `research/paid_relay/test_bonded.py::BondTests.test_only_winner_can_start_once` |
| PAY-54 | Keep the funded leader and break price ties deterministically. | `research/paid_relay/test_bonded.py::BondTests.test_rank_and_funded_replacement` |
| PAY-55 | Release funding if selection never occurs. | `research/paid_relay/test_bonded.py::BondTests.test_missed_selection_releases_funding` |
| PAY-56 | Refund job funding and forfeit the bond after missing output. | `research/paid_relay/test_bonded.py::BondTests.test_no_bound_output_returns_every_deposit` |
| PAY-57 | Check time available to prove before bidding. | `research/paid_relay/test_bonded.py::BondTests.test_worker_clock_and_early_window` |
| PAY-58 | Require matched evidence from one mature header and retain first payers. | `research/paid_relay/test_bonded.py::BondTests.test_same_header_first_payer_only` |
| PAY-59 | Pay both evidence contributors when delivery hits the cutoff. | `research/paid_relay/test_bonded.py::BondTests.test_two_payers_and_late_at_cutoff` |
| PAY-60 | Charge more for default than a worker can earn from cleanup. | `research/paid_relay/test_bonded.py::BondTests.test_self_cleanup_loses_money` |
| PAY-61 | Return collateral on success and pay the actual courier. | `research/paid_relay/test_bonded.py::BondTests.test_success_returns_bond_and_actual_courier_gets_paid` |
| PAY-62 | Keep earlier liabilities until evidence arrives. | `research/paid_relay/test_bonded.py::BondTests.test_park_preserves_debt_during_next_window` |
| PAY-63 | Measure both compact calls and the proof and opening bytes separately. | `research/paid_relay/test_bonded.py::BondTests.test_compact_floor_and_proof_lengths` |
| PAY-64 | Return deposits on cached evidence with no authenticated fee payer. | `research/paid_relay/test_bonded.py::BondTests.test_cached_facts_without_payer_still_refund` |
| PAY-65 | Reimburse a shared account proof once across two failed jobs. | `research/paid_relay/test_bonded.py::BondTests.test_shared_account_reward_paid_once` |
| PAY-66 | Recover the same preparation bytes using the accepted predecessor. | `research/paid_relay/test_pack20.py::DictionaryTests.test_exact_original_stage` |
| PAY-67 | Require an exact copy of the previous claim. | `research/paid_relay/test_pack20.py::DictionaryTests.test_exact_prior_claim` |
| PAY-68 | Check every field copied from the prior checkpoint. | `research/paid_relay/test_pack20.py::DictionaryTests.test_all_pieces_contribute` |
| PAY-69 | Reject malformed packets and extra data. | `research/paid_relay/test_pack20.py::DictionaryTests.test_no_other_framing` |
| PAY-70 | Fall back to the original encoding when the predecessor differs. | `research/paid_relay/test_pack20.py::DictionaryTests.test_different_predecessor_needs_fallback` |
| PAY-71 | Accept new proof bytes only with the same claim and opening roots. | `research/paid_relay/test_pack20.py::DictionaryTests.test_fresh_shape` |
| PAY-72 | Count the full proof run once across overlapping jobs. | `research/paid_relay/test_timing20.py::StopwatchTests.test_cold_elapsed` |
| PAY-73 | Reject missing work, impossible timings and dependency inversions. | `research/paid_relay/test_timing20.py::StopwatchTests.test_incomplete_tree` |
| PAY-74 | Reassemble the full proof and check the fixed root. | `research/paid_relay/test_timing20.py::StopwatchTests.test_uncompressed_reference` |
| PAY-75 | Limit page layouts and require installation in order. | `research/paid_relay/test_timing20.py::StopwatchTests.test_page_profile_limits` |
| PAY-76 | Compare the measured proving time against both opening times. | `research/paid_relay/test_earlier21.py::EarlierTests.test_cold_record_and_additional_duration` |
| PAY-77 | Count the next block as a chance to bid and release an unused budget. | `research/paid_relay/test_earlier21.py::EarlierTests.test_reactive_opening` |
| PAY-78 | Keep six separate budgets and respect midnight settlement. | `research/paid_relay/test_earlier21.py::EarlierTests.test_six_budgets_and_midnight` |
| PAY-79 | Require evidence and settled funds on an occupied slot. | `research/paid_relay/test_earlier21.py::EarlierTests.test_require_evidence_budget_and_slot` |
| PAY-80 | Keep the same deadline after a delay. | `research/paid_relay/test_earlier21.py::EarlierTests.test_delays_never_extend_the_deadline` |
| PAY-81 | Lock the intended allowance only once. | `research/paid_relay/test_earlier21.py::EarlierTests.test_auction_uses_only_one_budget` |
| PAY-82 | Reject new bids after close even if the selection block is empty. | `research/paid_relay/test_earlier21.py::EarlierTests.test_no_reopening_at_skipped_selection` |
| PAY-83 | Check height again before awarding work and binding an output. | `research/paid_relay/test_earlier21.py::EarlierTests.test_stale_at_award_or_binding` |
| PAY-84 | Enforce the worker and binding deadline. | `research/paid_relay/test_earlier21.py::EarlierTests.test_winner_binds_only_before_cutoff` |
| PAY-85 | Require timely delivery and distinguish missing evidence. | `research/paid_relay/test_earlier21.py::EarlierTests.test_strict_delivery_and_missing_evidence` |
| PAY-86 | Count the 64 reused jobs once and check both delivery clocks. | `research/paid_relay/test_repeat21.py::RepeatTests.test_cache_and_lanes` |
| PAY-87 | Check each gas result against the input cap and publication. | `research/paid_relay/test_repeat21.py::RepeatTests.test_same_statement_per_installation` |
| PAY-88 | Compare lifetime gas across installations with measured cold and returning receipts. | `research/paid_relay/test_lifetime.py::LifetimeTests.test_all_cold_capable_installations` |
| PAY-89 | Check the gas ceiling and first-year affordability under both proposals. | `research/paid_relay/test_lifetime.py::LifetimeTests.test_ceiling_and_service` |
| PAY-90 | Test both measured durations at every opening on both bid clocks. | `research/paid_relay/test_rolling.py::RollingTests.test_every_window_and_bid_clock` |
| PAY-91 | Exclude missed slots and refuse duplicate reservations. | `research/paid_relay/test_rolling.py::RollingTests.test_startup_gaps_and_no_bid` |
| PAY-92 | Carry a funded award across midnight and reuse a proved refund once. | `research/paid_relay/test_rolling.py::RollingTests.test_midnight_restart_pending_and_refund` |
| PAY-93 | Protect earlier liabilities and refuse an award after its issuance day. | `research/paid_relay/test_rolling.py::RollingTests.test_supply_backlog_and_late_award` |
| PAY-94 | Cap free, locked and reserved amounts together. | `research/paid_relay/test_rolling.py::RollingTests.test_cap_and_earnings` |
| PAY-95 | Check the last feasible cold award after skipped blocks. | `research/paid_relay/test_rolling.py::RollingTests.test_last_feasible_award_after_skips` |
| PAY-96 | Settle all six modeled awards and reconcile the validator share. | `research/paid_relay/test_rolling.py::RollingTests.test_six_awards_and_payment` |
| PAY-97 | Refund the selected pool on a missed award and leave other requests open. | `research/paid_relay/test_bonded.py::BondTests.test_missed_selection_refunds_only_the_selected_pool` |
| PAY-98 | Allow enough time to bid, select and bind before reserving an opening. | `research/paid_relay/test_rolling.py::RollingTests.test_opening_requires_room_for_bidding_and_binding` |
| PAY-99 | Require a priced job before commitment or settlement. Match cash locks to active and pending jobs. | `research/paid_relay/test_rolling.py::RollingTests.test_unpriced_hold_and_price_transition` |
| PAY-100 | Schedule the seven early frames with two workers and respect dependency completion. | `research/paid_relay/test_lifetime.py::LifetimeTests.test_arrival_schedule` |
| PAY-101 | Price mined attempts separately and check first-opening budgets across the issuance schedule. | `research/paid_relay/test_lifetime.py::LifetimeTests.test_mined_attempts_and_issuance` |
| PAY-102 | Reconcile native credits, refunds, fees, cleanup and a missed award across settlement. | `research/paid_relay/test_rolling.py::RollingTests.test_two_day_worker_balances` |

## Applications and transactions

See the [state readers](../../test/r19/state/StateFacts.t.sol) and [transaction checks](../../test/r19/state/NativeTransaction.t.sol).

| ID | Requirement | Evidence |
| --- | --- | --- |
| APP-1 | A batch reads every key at one state commitment. | `StateFactsGeneratedTest.testEveryKeyUsesOneStateCommitment` |
| APP-2 | Reject an omitted proof or a different bridge pin. | `StateFactsGeneratedTest.testRefuseEmptyBatchMissingProofAndChangedBridgePin` |
| APP-3 | Distinguish proven absence from omission and a personal rating. | `StateFactsNativeTest.testGenuineRepAbsenceIsSeparateFromOmissionAndPersonalRating` |
| APP-4 | Do not mix subjects or roots. | `StateFactsValidatorTest.testNoMixingRootsOrSubjects` |
| APP-5 | A historical read needs the finalized field and the earlier proof. | `EarlierFactsTest.testEarlierRequiresFinalizedFieldAndItsOwnProof` |
| APP-6 | Distinguish transaction inclusion from a paired execution result. | `NativeTransactionTest.testNativeInclusionOnly` `NativeTransactionTest.testNativePairedExecutionResult` |
| APP-7 | Reject changed result fields and handle a genuine nonzero code. | `NativeTransactionTest.testRejectChangedResultFields` `NativeTransactionTest.testNonzeroExecutionCodeAtSecondIndex` |
| APP-8 | Check both realization slots and the charged repeat in the signed action summary. | `research/r20_native/test_boundaries.py::BoundaryTests.test_signed_clock_summary` |

## Stateful contract models

Each model runs sequences of actions and checks the contract against the expected outcome. Follow the link in each section to see which inputs can change and which assumptions the test fixes.

### Admissions and message delivery

The [admission model](../../test/r19/MessageModel.t.sol) supplies synthetic checkpoints and independently builds lists with CALL, VOID and closed entries. It checks the register and admissions contract. The test lines stop before application execution.

| ID | Requirement | Evidence |
| --- | --- | --- |
| MSG-1 | For restricted lines, bind admission to the register, line, issuer and message kind. | `MessageModelTest.invariant_AdmissionBindsRegisterIssuerAndKind` |
| MSG-2 | Once a line consumes an entry, reject the same entry under later list roots. | `MessageModelTest.invariant_ConsumedExactlyOnceAcrossPrefixes` |
| MSG-3 | Advance only the register whose delivery succeeds. | `MessageModelTest.invariant_RegisterPacingIsIndependent` |
| MSG-4 | Wait for both the selected checkpoint's notice period and the entry's start time. Reject delivery at expiry. | `MessageModelTest.invariant_NoticeAndExpiryUseSelectedCheckpoint` |
| MSG-5 | Leave the entry available for retry if execution fails. | `MessageModelTest.invariant_FailedExecutionLeavesRetryAvailable` `MessageModelTest.testInterleavedAdmissionNoticeRetryAndReplay` |
| MSG-6 | Report the delivered entry and the relayer that completed it. | `MessageModelTest.invariant_DeliveryBindsEntryAndRelayer` |
| MSG-7 | Require the entry and its path to match the selected list. | `MessageModelTest.invariant_OnlyMatchingListOpeningsDeliver` |

### Token supply and gateway returns

The [gateway model](../../test/r19/GatewayModel.t.sol) uses fixed synthetic checkpoint roots, two relayers and three holders. It checks the destination token and return events. It assumes source finality and leaves return settlement to the source chain.

| ID | Requirement | Evidence |
| --- | --- | --- |
| GW-1 | Count 1,000 units for the first lock and one for the refill, regardless of later burns. | `GatewayModelTest.invariant_LocksBackLifetimeMints` |
| GW-2 | Keep supply within the cap. Supply plus units returned or destroyed must equal lifetime mints. | `GatewayModelTest.invariant_SupplyAndBurnsReconcile` `GatewayModelTest.testElapsedTimeCannotCreateSupplyRoom` |
| GW-3 | Match each holder's balance to the independent transfer ledger. | `GatewayModelTest.invariant_HolderBalancesMatch` |
| GW-4 | Spend a finite allowance only on successful delegated transfers. | `GatewayModelTest.invariant_AllowancesMatch` |
| GW-5 | Consume each gateway index once across both relayers. Leave the token's indices untouched. | `GatewayModelTest.invariant_ConsumptionIsLineScoped` |
| GW-6 | Set the next allowed block two blocks after the last successful mint. | `GatewayModelTest.invariant_OnlyMintAdvancesRegisterClock` |
| GW-7 | Share one consecutive sequence and one four-block cooldown across returns and destruction. | `GatewayModelTest.invariant_BurnSequenceAndCooldown` `GatewayModelTest.testRejectedLocksThenRefillAndExit` |
| GW-8 | Expire each lock independently. Minting the first lock at the last second cannot extend the refill window. | `GatewayModelTest.testFirstLockExpiresUnspent` `GatewayModelTest.testLastSecondFirstLockCannotReopenExpiredRefill` |

### Escrow releases and refunds

The [escrow models](../../test/r19/EscrowModel.t.sol) use fixed admission and skip proofs against synthetic checkpoints. One models a loss of ether. The other uses a single test token. The results apply to those fixtures.

| ID | Requirement | Evidence |
| --- | --- | --- |
| ESC-1 | Reconcile nominal deposits with amounts owed, released and refunded. Track losses separately. | `EtherEscrowModelTest.invariant_NominalDepositsEqualOwedPlusReleases` `TokenEscrowModelTest.invariant_NominalDepositsEqualOwedPlusReleases` |
| ESC-2 | Pay only the recipient bound to the release. | `EtherEscrowModelTest.invariant_OnlyTheBoundRecipientReceivesValue` `TokenEscrowModelTest.invariant_OnlyTheBoundRecipientReceivesValue` |
| ESC-3 | Check the deposit sequence, deadline and cooldown after each step. | `EtherEscrowModelTest.invariant_DepositSequenceDeadlineAndCooldown` `TokenEscrowModelTest.invariant_DepositSequenceDeadlineAndCooldown` |
| ESC-4 | Consume the entry and advance the register clock only when the release succeeds. Account for any loss before payment. | `EtherEscrowModelTest.invariant_ConsumptionAndPacingCommitWithPayment` `TokenEscrowModelTest.invariant_ConsumptionAndPacingCommitWithPayment` |
| ESC-5 | Match reserved ether to outstanding claims and restrict withdrawal to each claimant. | `EtherEscrowModelTest.invariant_ReservedEtherMatchesExclusivePullClaims` `EtherEscrowModelTest.testLossAndRefundCannotConsumeDeferredClaims` |
| ESC-6 | Remove only the refunded deposit after a skip. | `EtherEscrowModelTest.invariant_SkipRefundDeletesOnlyTheSkippedDeposit` |
| ESC-7 | On deposit failure, roll back the transfer and any permit in the same transaction. Preserve previously granted allowances. | `TokenEscrowModelTest.invariant_PermitAndTransferRollBackTogether` `TokenEscrowModelTest.testInlineAndPreminedPermitRollbackAtExpiryAndTransferFailure` |
| ESC-8 | On the same ether release list, admit an entry at the notice boundary and refuse another at expiry. | `EtherEscrowModelTest.testNoticeAndExpiryApplyToTheSameFixedList` |

### NETWORK calls and cancellations

The [NETWORK model](../../test/r19/NetworkModel.t.sol) uses two accounts on one open register with test ether and a counter. It interleaves eight CALL entries and eight corresponding VOID entries at one synthetic checkpoint. It checks each receipt against the expected result.

| ID | Requirement | Evidence |
| --- | --- | --- |
| NET-1 | Consume each CALL at most once and only on success. | `NetworkModelTest.invariant_callConsumption` |
| NET-2 | Consume each VOID at most once and only on success. | `NetworkModelTest.invariant_voidConsumption` |
| NET-3 | Advance past a call only after execution, cancellation or expiry. | `NetworkModelTest.invariant_sequenceProgress` `NetworkModelTest.testSkipExpiredAndVoidedPredecessors` |
| NET-4 | Bind each cancellation to the previous expiry and a consumed VOID for an unexecuted call. | `NetworkModelTest.invariant_cancellationLinks` `NetworkModelTest.testVoidsBeforeAfterAndBetweenDeliveries` |
| NET-5 | Share one four-block delivery cooldown across both accounts. | `NetworkModelTest.invariant_globalPacing` |
| NET-6 | Match each recipient's receipts to the amounts from successful calls. | `NetworkModelTest.invariant_recipientAmounts` |
| NET-7 | Subtract only successful payments from each account's treasury. | `NetworkModelTest.invariant_treasuryBalances` |
| NET-8 | Apply counter changes only for successful calls and preserve them on failed retries. | `NetworkModelTest.invariant_counterEffects` `NetworkModelTest.testRollbackThenRetryFromDifferentRelay` |
| NET-9 | Check the route, sender, authority and payload for CALL and VOID before consuming either entry. | `NetworkModelTest.testRouteCallerAuthorityAndPayloadForBothKinds` |

### Identity and TDH readers

The [reader models](../../test/r19/ConsumerModel.t.sol) use the Rule 19 readers with synthetic Rust fixtures and test checkpoint pins. They compare historical and current claims as the head changes. They assume the pins are final.

| ID | Requirement | Evidence |
| --- | --- | --- |
| ID-1 | Keep the original principal and rating for a fixed campaign as the live binding changes. | `IdentityConsumerTest.invariant_FixedCampaignKeepsOriginalPrincipal` |
| ID-2 | Allow one claim per eligible principal across wallet aliases. Reject stale proofs and callers without the binding. | `IdentityConsumerTest.invariant_LiveClaimsFollowCurrentBinding` `IdentityConsumerTest.testClaimAcrossRebindingAndCampaigns` |
| ID-3 | Accept a present zero at the nonnegative threshold only with an active binding. Reject negative or absent ratings. | `IdentityConsumerTest.invariant_PresentZeroRequiresActiveBinding` |
| ID-4 | Require the latest checkpoint and matching proofs through the inclusive source age limit. | `IdentityConsumerTest.invariant_LiveProofsFollowSourceAgeAndHead` |
| ID-5 | Keep the historical wallet and consolidated TDH amounts tied to their cycle after a head change. | `TdhConsumerTest.invariant_HistoricalWalletTracksExactCycle` |
| ID-6 | Use the latest applied day and the inclusive source age limit, regardless of when the checkpoint was pinned. | `TdhConsumerTest.invariant_CurrentWalletRequiresFreshAppliedDay` `TdhConsumerTest.testEveryWalletAcrossTheDayChange` |
| ID-7 | Reject a different day, wallet, rule or leaf in the wallet proof. | `TdhConsumerTest.invariant_WalletWitnessCannotCrossDaysOrAccounts` |

### Custody and wrapped supply

The [vault ledger](../../test/VaultLedger.t.sol) pairs two ERC-1155 vaults. One holds the original tokens and the other issues wrapped tokens. The test controls transport and tracks two holders and two token IDs. After each sequence, `afterInvariant` delivers the pending messages and redeems all wrapped balances. It checks that escrow, wrapped supply and amounts in transit all return to zero.

| ID | Requirement | Evidence |
| --- | --- | --- |
| VAULT-1 | Account for the 1,000 original units of each token ID across both holders and the custody vault. | `VaultLedgerTest.invariant_originalSupply` |
| VAULT-2 | Match escrow to the actual token balance of the custody vault for each ID. | `VaultLedgerTest.invariant_backedByCustody` |
| VAULT-3 | Match the issuing vault's records to outstanding wrapped supply. | `VaultLedgerTest.invariant_issuedMatchesSupply` |
| VAULT-4 | Match each holder's balances to the ledger on both routes. | `VaultLedgerTest.invariant_perHolderBalances` |
| VAULT-5 | Reconcile escrow with wrapped supply plus all units in transit in both directions. | `VaultLedgerTest.invariant_inFlightBacking` `VaultLedgerTest.testReturnBeforeEarlierDelivery` |
| VAULT-6 | Use consecutive deposit numbers on each route. | `VaultLedgerTest.invariant_depositSequence` |
| VAULT-7 | Match each receiving vault's accepted message count to deliveries from the opposite route. | `VaultLedgerTest.invariant_deliveryAccounting` |
| VAULT-8 | Record no escrow on the issuing route and no issuance on the custody route. | `VaultLedgerTest.invariant_routeSeparation` |

## Earlier decision replay

The [earlier protocol](../protocol.md) uses a different schedule, signature suite and authority model from the Keccak trial.

| ID | Requirement | Evidence |
| --- | --- | --- |
| OLD-1 | Reject an unfinalized or altered decision. | `NativeReplayTest.testUnfinalizedOrAlteredDecisionCannotSpend` `NativeReplayTest.testFuzzChangedLeafIsNeverApproved` |
| OLD-2 | Expiry and execution exclude one another. | `NativeReplayTest.testExpiryAndPaymentAreExclusive` |
| OLD-3 | A changed target or failed call must leave the authorized action retryable. | `NativeReplayTest.testChangedTargetAndFailureAreRetryable` |
| OLD-4 | Reject a retired voter and duplicate votes. | `NativeReplayTest.testWrongRosterOrBeaconAndRetiredSeat` `NativeReplayTest.testNativeQuorumBoundaryAndDuplicateVotes` |
| OLD-5 | Reject the wrong destination and proof order. | `NativeReplayTest.testRejectsWrongDestinationChainAndWrongProofOrder` |
| OLD-6 | Bind staged votes to the entire transition. | `NativeReplayTest.testStagesAreBoundToTheEntireTransition` |

## Earlier symbolic checks

The [formal guide](../../formal/README.md) lists assumptions and solver bounds. The asset model assumes finality. Its checks do not prove the current verifier or reward logic.

| ID | Requirement | Evidence |
| --- | --- | --- |
| SYM-1 | Preserve asset accounting, replay protection and atomicity across operations. | `BridgeInvariantTest.invariant_assetsReplayAndAtomicity` |
| SYM-2 | Conserve ETH and escrowed tokens during deposit and release. | `BridgeSymbolicTest.check_ethConservation` `BridgeSymbolicTest.check_erc20LockRelease` |
| SYM-3 | Mint and burn the expected native token supply. | `BridgeSymbolicTest.check_native20MintBurn` |
| SYM-4 | A failed receiver leaves the claim available. | `BridgeSymbolicTest.check_failedReceiverRestoresClaim` |
| SYM-5 | Only one terminal outcome is possible. | `BridgeSymbolicTest.check_exclusiveTerminalPath` |
| SYM-6 | A different nonce or message position cannot settle the claim. | `BridgeSymbolicTest.check_cannotSubstituteNonceOrPosition` |
| SYM-7 | Rehashing a changed amount cannot authorize it. | `BridgeSymbolicTest.check_rehashCannotChangeAmount` |
| SYM-8 | Track individual token ownership and supply by ID. | `BridgeSymbolicTest.check_721CustodyFollowsOwner` `BridgeSymbolicTest.check_1155SupplyById` |
| SYM-9 | Accept deposits only inside the admission window. | `BridgeSymbolicTest.check_admissionWindow` |
| SYM-10 | Open the final entry of a three-entry outbox with the exact path. | `BridgeSymbolicTest.check_oddOutbox` |
| SYM-11 | Count absent weight in the earlier two-entry quorum calculation. | `BridgeSymbolicTest.check_nativeWeightedThreshold` |
| SYM-12 | Staged roster bitmaps must match direct tallying. | `BridgeSymbolicTest.testEveryStagedRosterBitmap` |

## Open qualification gaps

These rows identify missing evidence. They grant no permission to make a live transaction.

| ID | Requirement | Evidence |
| --- | --- | --- |
| GAP-1 | Document the selection of the trusted first checkpoint for a live deployment and reproduce its root from an independent Validator record. | OPEN |
| GAP-2 | Demonstrate recovery and subsequent updates across arbitrary gaps beyond the bounded Keccak trial. | OPEN |
| GAP-3 | Establish sustainable prover and relay economics under observed production demand and contention. | OPEN |

## Maintaining the catalogue

Add one row per rule and extend the corresponding number range in [the checker](../../tools/check_rules.py). Use exact contract and function names for Foundry, or the registered file and function for Python. Each reference must resolve uniquely. Update the gap list only with a reviewed change. When evidence closes a gap, retain the ID and replace the marker with its evidence.

The checker flags unmapped invariant and symbolic functions in Foundry test files. It also requires a reference for every test in the listed reward and stateful model suites and for each registered Python check. Other suites have selected examples. It does not discover new requirements in ordinary prose.

[Documentation](../README.md)
