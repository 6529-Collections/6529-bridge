# Reproducing the Rule Set 19 application trials

These measurements cover synthetic inputs and a local EVM on chain 31337. The four application fixtures use supplied roots. Separate suites follow signed checkpoint histories from local pins. The mapped history seeds identity updates. Three checked histories use signed native transactions. All assume a selected branch and correct source execution. No run establishes a live route. Fee, delay and witness availability budgets remain open.

- [Start from clean inputs](#start-from-clean-inputs)
- [What the application traces establish](#what-the-application-traces-establish)
- [Calls, storage and fees](#calls-storage-and-fees)
- [Shared mapped history](#shared-mapped-history)
- [Checked identity schedule](#checked-identity-schedule)
- [Checked NETWORK and asset costs](#checked-network-and-asset-costs)
- [Mapped finality and recovery](#mapped-finality-and-recovery)
- [Limits and unresolved work](#limits-and-unresolved-work)

## Start from clean inputs

Use two fresh source archives of the same integrated revision. Record its commit and tree. Save each generated report outside the archives. Use the [repository dependencies](../../README.md) from a local cache, including Python 3.12, OpenSSL with SLH-DSA-SHA2-128s, Forge 1.7.1 and Solidity 0.8.37. Allow memory for JSON traces. The legacy replay alone emits about 184 MB before parsing. Run from the root of each archive.

The baseline is bridge c632e8f3b733cda7dc94513920edf420df9799e0. The application measurements use 70a92b8f6485b5142a17203c4c9a535c3ce295a1 and validator bd0c6069bf03b4440a83034741d14a91654fd318. The signed measurements use 4aa81803e37d38fcca18c60f0e5ea2ed0dbcec9e. The supplied-root reports still agree byte for byte with the earlier run. The [checked history](../../fixtures/r19/checked-schedule/history.json) has SHA-256 `fa809348d657460af37e13410ceea04925853949c3ab87f4c1392837c87163bd`. The [mapped clock](checkpoints.md) uses a test schedule with two reported faults. Treat every result as fixture evidence. Use the [fixture builder](../../tools/r19/rebuild.py) with a local copy of the public validator and cached Rust 1.96.0 dependencies. Compare the regenerated files byte for byte before using them. Never replace an expected answer to resolve a difference. Record the revision and divergent step.

```sh
python -B -m unittest tools.r19.reproduce_test native.test_ledger ethproof.test_ethproof
forge test --offline -j 2 --fuzz-seed 0x6529 --match-contract 'NativeReplayTest|IdentityObservationTest|AssetEscrowTest|AssetRepresentationTest|AssetETHTest'
python -B -m tools.r19.reproduce
python -B -m tools.r19.reproduce --claims
python -B -m tools.r19.reproduce --storage --trace EscrowTest.testWithdrawAndConsumption --trace GatewayTest.testRoundTrip --trace NetworkAccountTest.testNetworkCounterVoidAndPayment
python -B -m tools.r19.reproduce --storage --trace EscrowTokenTest.testTokenRoundTripUsesValidatorRootAndBaseUnits
```

The [reporter](../../tools/r19/reproduce.py) runs Forge offline and requires a single successful test per requested trace. Compare the JSON field by field except for durations ending in `_ns`. Retain reverted calls for diagnosis. The four application measurements agreed across two runs. The five earlier Forge suites passed 32 tests. The Python command passed 31.

For each signed history, use the [local rule profile](../../r19/manifest.json) and check the independent reader before measuring lag. The lag command reads the exported fields and cannot verify signatures. It also lists native fees, transaction bytes and resource units by slot.

```sh
forge test --offline -j 2 --fuzz-seed 0x6529 --match-contract 'CheckpointReplayTest|HistoryEligibilityTest'
python -B -m finality.replay
python -B -m tools.r19.reproduce --history fixtures/r19/finality/history.json
python -B -m tools.r19.reproduce --trace HistoryEligibilityTest.testOnlyOneWalletCanUseFinalizedNic --trace CheckpointReplayTest.testValidatorHistory
python -B -m tools.r19.reproduce --trace HistoryAssetsTest.testBothAssetLinesFromSignedHistory --trace HistoryNetworkTest.testCallBeforeVoidDeliveryAtNoticeBoundary
```

## What the application traces establish

* **Identity.** The reporter rebuilds claim calldata from the three validator proofs and predicts each event from the action, principal, wallet and source snapshot. At height 4, A qualifies with NIC 100. B shares A's principal, fails on the same action and succeeds on a different one. The failed call adds zero storage slots. The fixed-root proof and the signed history have different roots at height 4. Their witnesses cannot be combined.
* **Escrow.** The test compares deposit and consumption logs with validator event bytes. A deposit of 100 and payment of 15 leave both the balance and obligation at 85. A second withdrawal fails. A separate six-decimal token test repeats the flow in base units using a permit.
* **Gateway.** The test checks consumption and burn bytes, mints 100, transfers 40 and burns 15. Balances of 60 and 25 sum to 85.
* **NETWORK.** The test checks three consumption logs, one cancellation, one counter increment and one payment of 15 test wei. Early, out-of-order and duplicate attempts do not add successful calls.

The [return replays](../../tools/r19/return_events/README.md) separately exercise interrupted validator delivery and store restarts. The asset and NETWORK rows measure the Ethereum portion only. Their tests compare event bytes against validator fixtures. Independent Ethereum finality, native acknowledgement and settlement timing require separate evidence. Never add the identity history's relay bill to those paths without a proved relationship between their histories.

## Calls, storage and fees

The reporter counts outer CALLs from the test, excluding Forge cheat codes. Callee gas includes nested calls. It excludes caller-side ABI encoding, fixture I/O, deployment and static reads from the test. The table counts each successful call as one hypothetical transaction. The opcode trace counts net new nonzero storage words across successful subcalls. It excludes reverted subtrees, bytecode and database overhead. Use `--storage` only on small traces because it records every opcode.

| Local step | Calldata bytes | Callee gas | Estimated gas | Net slots |
| --- | ---: | ---: | ---: | ---: |
| Escrow activation | 3,908 | 148,258 | 203,310 | 4 |
| Deposit | 4 | 118,008 | 139,072 | 4 |
| Withdraw | 708 | 117,411 | 144,507 | 2 |
| Token deposit with permit | 164 | 205,926 | 228,458 | 5 |
| Token withdrawal | 676 | 123,621 | 150,181 | 3 |
| Gateway activation | 3,876 | 554,418 | 612,270 | 3 |
| Mint | 1,892 | 162,457 | 200,697 | 6 |
| Transfer | 68 | 25,016 | 46,588 | 1 |
| Return burn | 36 | 30,037 | 51,241 | 1 |
| NETWORK cancellation | 772 | 91,459 | 119,351 | 3 |
| Counter | 932 | 89,746 | 118,602 | 3 |
| Payment | 900 | 77,419 | 105,787 | 1 |
| Fixed-root claim A | 2,852 | 63,911 | 113,407 | 1 |
| Separate action B | 2,916 | 66,360 | 116,868 | 1 |

For the Prague estimate, count one token per zero calldata byte and four per nonzero byte. Add 21,000 to the larger of ten times the tokens or callee gas plus four times the tokens. Assume no access list or refund. Tests share warm state, even across some deliberate failures. Actual transaction gas can differ. Failed transactions can also cost gas. No transaction was submitted.

The fee scenarios use hypothetical effective prices in gwei. Each amount is in ETH, excluding the value transferred. ETH escrow and gateway totals include activation once. The token test starts after activation. Ongoing escrow and gateway calls alone cost an estimated 283,579 and 298,526 gas respectively.

| Successful sequence | Calls | Estimated gas | Low 1 | Normal 10 | High 100 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Escrow | 3 | 486,889 | 0.000486889 | 0.00486889 | 0.0486889 |
| Token escrow | 2 | 378,639 | 0.000378639 | 0.00378639 | 0.0378639 |
| Gateway | 4 | 910,796 | 0.000910796 | 0.00910796 | 0.0910796 |
| NETWORK | 3 | 343,740 | 0.000343740 | 0.0034374 | 0.034374 |
| Fixed-root claim A | 1 | 113,407 | 0.000113407 | 0.00113407 | 0.0113407 |
| Mapped history through head 12 | 12 | 10,732,448 | 0.010732448 | 0.10732448 | 1.0732448 |
| Claim at finalized height 4 | 1 | 126,759 | 0.000126759 | 0.00126759 | 0.0126759 |
| Head 12 and one claim | 13 | 10,859,207 | 0.010859207 | 0.10859207 | 1.0859207 |
| Signed asset example | 17 | 12,041,153 | 0.012041153 | 0.12041153 | 1.2041153 |
| Signed NETWORK example after head 2 | 10 | 7,663,630 | 0.00766363 | 0.0766363 | 0.766363 |

## Shared mapped history

The last two rows use the four-entry outbox on the same synthetic branch as the signed identity test. Run them independently. Adding all three totals would count the same relay work more than once.

* Two line activations, a 100-unit deposit, a 100-unit mint and a withdrawal of 15 use 11,220 calldata bytes and an estimated 1,308,705 gas after excluding the 12 relays. The source history already includes a synthetic deposit. Matching event bytes does not establish a causal round trip.
* The NETWORK example assumes source approval. Setup includes blocks 1 and 2. The measured run relays blocks 3 through 10, increments the counter at the seven-day boundary and consumes a late VOID. The last two calls use 1,704 bytes and an estimated 209,416 gas. Cancellation cannot undo the completed increment.

### Sharing checkpoint costs

The reporter lists initial roster and relay calls under `setup_relay` when a test performs them in setup. It groups subsequent receiver calls up to each AcceptedFixture event under `checkpoint_intervals`. Calls after the last acceptance contribute to `remaining_relay_gas`. A failed delivery adds no progress. Keep any gas spent on failures separate from these totals.

In the 34-block example the first ten relays cost 8,938,581 estimated gas. The next two add 1,781,867 to finalize height 4. The twelve relays and one roster opening during the stall cost 10,039,531 before the next acceptance at head 30. Initial roster opening in the claim test costs another 1,293,297 for 2,980 bytes. The NETWORK setup also includes two relay calls costing 586,365 and 933,302.

An additional user of an accepted checkpoint pays only for the application call. The claim example estimates 126,759 gas. If 100 independent claims cost the same and share the first 12 relays, their average including that relay work is about 234,083 gas per claim. This arithmetic assumes the same witness size and storage cost. It excludes setup. The separate claim test spends 12,000 more on the first ten relays than the checkpoint test because their access patterns differ.

At 221d1a7 the 12 mapped relays and claim cost an estimated 10,844,187 gas. The current receiver carries the transaction section in each frame. Even an empty section adds 64 calldata bytes.

## Checked identity schedule

The identity replay uses 19 schedule entries and signed identity and rating transactions. The [local profile](../../checked_schedule/README.md) passes the rehearsal checks. The ordinary schedule constructor rejects these entries. The receiver relies on test pins and source execution. It starts after the supplied parent at height 7. It covers slots 432 through 482 with six validators, hourly slots and two slots per epoch. The 24-day activity window and 30-day lease keep the six keys active. The shorter original settings yielded no finalized checkpoints.

```sh
forge test --offline -j 2 --fuzz-seed 0x6529 --match-contract 'CheckedIdentityTest|CheckedScheduleReplayTest|CheckpointReplayTest|HistoryEligibilityTest|HistoryAssetsTest|HistoryNetworkTest|PaidNetworkReplayTest|CheckedNetworkTest|CheckedAssetsTest|CheckedAssetsReplayTest'
python -B -m finality.replay --checked
python -B -m tools.r19.reproduce --history fixtures/r19/checked-schedule/history.json
python -B -m tools.r19.reproduce --trace CheckedScheduleReplayTest.testCheckedHistory --trace CheckedIdentityTest.testClaimRequiresFinalizedCreationAndRating
```

The first nine frames finalize slot 432 at slot 440. The interval costs 8,164,199 estimated gas. Finalizing slot 456 at slot 464 adds 1,795,517 after the preceding checkpoint. The longest interval takes 12 frames and a roster opening, costing 10,253,279. The peak lag after first progress is 19 hours. The steady two-frame intervals and the stall appear separately in the JSON.

| Successful sequence | Calls | Estimated gas | Low 1 | Normal 10 | High 100 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial roster | 1 | 1,293,523 | 0.001293523 | 0.01293523 | 0.1293523 |
| 51 frames and two rotations | 53 | 45,492,553 | 0.045492553 | 0.45492553 | 4.5492553 |
| Claim test through slot 464, including setup | 35 | 31,833,749 | 0.031833749 | 0.31833749 | 3.1833749 |
| Current claim only | 1 | 124,130 | 0.00012413 | 0.0012413 | 0.012413 |
| Snapshot claim only | 1 | 120,361 | 0.000120361 | 0.00120361 | 0.0120361 |
| Through slot 464 and one current claim | 36 | 31,957,879 | 0.031957879 | 0.31957879 | 3.1957879 |

The 51 frames and two rotations yield 17 acceptances. They use 150,996 calldata bytes excluding the initial roster. The claim test starts by opening the roster and relaying four frames in setup. Those five calls cost 4,701,714 gas. The next 30 receiver calls cost 27,132,035. At height 32 the active wallet meets NIC 31. The score falls to 30 at height 34. Current claims fail when that later checkpoint becomes final. The test allows age up to 10 hours and 12 seconds. A current claim uses 2,980 calldata bytes and 67,222 callee gas. A separate snapshot claim uses 2,980 bytes and 63,453 callee gas. The estimate for one current claim excludes the snapshot charge, although the test runs both in the same EVM state. Another consumer can reuse the accepted checkpoint without paying the relay cost again.

## Checked NETWORK and asset costs

The [voted call](../../checked_schedule/network.md) and [two asset routes](../../checked_schedule/assets.md) each use their own schedule. Run both readers. Match each trace's checkpoint roots in order against the distinct finalized roots from the corresponding reader. Ignore the leading zero roots. The application tests can stop early. All ten signed traces matched their readers. The four groups of trace reports agreed byte for byte between assembly and a clean archive.

```sh
python -B -m finality.replay --checked-network
python -B -m tools.r19.reproduce --history fixtures/r19/checked-network/history.json
python -B -m tools.r19.reproduce --trace PaidNetworkReplayTest.testSignedNetworkHistory --trace CheckedNetworkTest.testVotedCallAfterFinalityAndNotice
python -B -m finality.replay --checked-assets
python -B -m tools.r19.reproduce --history fixtures/r19/checked-assets/history.json
python -B -m tools.r19.reproduce --trace CheckedAssetsReplayTest.testSignedAssetHistory --trace CheckedAssetsTest.testSignedAssetRoundTrip
```

The table uses the application traces. Each total adds `receiver_including_setup` and `other_calls` once. Check it against `combined_including_setup`. Setup includes only relay and roster work. The figures exclude deployment and failed calls. The fee columns use the same hypothetical gwei prices as above.

| Successful calls | Count | Bytes | Estimated gas | Low 1 | Normal 10 | High 100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| NETWORK receiver to slot 450 | 20 | 61,232 | 18,971,208 | 0.018971208 | 0.18971208 | 1.8971208 |
| Increment | 1 | 868 | 134,893 | 0.000134893 | 0.00134893 | 0.0134893 |
| NETWORK total | 21 | 62,100 | 19,106,101 | 0.019106101 | 0.19106101 | 1.9106101 |
| Asset receiver to slot 490 | 62 | 184,248 | 56,181,953 | 0.056181953 | 0.56181953 | 5.6181953 |
| Both lines including activation | 7 | 11,612 | 1,424,212 | 0.001424212 | 0.01424212 | 0.1424212 |
| Asset total | 69 | 195,860 | 57,606,165 | 0.057606165 | 0.57606165 | 5.7606165 |

* **NETWORK.** At slot 450 the sixth checkpoint finalizes the CALL at slot 442. The last two frames cost 1,835,836 gas. Acceptance takes eight hours and 12 seconds. After seven days of notice, 57,588 seconds remain before expiry. The counter increments once for 107,073 callee gas. The register emits the expected log. This run stops before native acknowledgement. The separate 51-frame replay accepts 17 checkpoints for 47,909,540 gas including setup. The later [validator continuation](../../checked_schedule/network.md#return-event) at 80126b8 processes the captured log in slot 621. That block has yet to finalize when the continuation stops. Its costs are outside the table.
* **Assets.** The receiver accepts 21 checkpoints. A 12-frame stall and roster opening cost 10,503,410 gas through slot 480. The last two frames add 1,835,377 through slot 490, when the cleared withdrawal hold becomes provable. Both outstanding balances are 85. The replay without application calls costs 56,179,953 including setup. Different access patterns add 2,000 gas in the application test. The two routes share relay work.

| Asset call | Bytes | Callee gas | Estimated gas |
| --- | ---: | ---: | ---: |
| Gateway activation | 4,420 | 564,311 | 638,835 |
| Escrow activation | 4,356 | 153,968 | 227,168 |
| Deposit | 4 | 118,008 | 139,072 |
| Mint | 2,020 | 162,079 | 204,323 |
| Transfer | 68 | 25,016 | 46,588 |
| Return burn | 36 | 30,037 | 51,241 |
| Withdraw | 708 | 89,889 | 116,985 |

The five calls after activation cost 558,209 estimated gas together. These tests trust the synthetic Ethereum heads. Comparing emitted logs with attested events cannot establish Ethereum finality.

### Native charges

Sum `transactions_by_slot` for the indicated slots only. Each fee is the sum of `feePaid` in native base units. The figures exclude balances moved and unrelated identity transactions on the two other histories. Keep these amounts separate from the Ethereum estimates.

| Signed transactions | Slots | Count | Encoded bytes | Resource units | Native fee |
| --- | --- | ---: | ---: | ---: | ---: |
| Identity and ratings | 433, 434, 435, 457 | 5 | 1,583 | 1,105,050 | 1195352834276421201 |
| Register proof and voted call | 437, 440, 441, 442 | 4 | 2,208 | 1,527,912 | 825928540225353421 |
| Three listings, lock, transfer and withdrawal | 437, 458, 467, 468 | 6 | 2,705 | 3,130,292 | 624365969225183907 |

### Earlier runs

Receiver changes for SYSTEM and the second rule 19 activation changed gas. The finalization slots and 19-hour peak lag stayed the same. At 91ddc5c the mapped claim with 12 relays cost 10,866,385 excluding setup. The checked current claim through slot 464 cost 31,978,427 including setup. At 29c45ad those figures were 10,858,854 and 31,956,999. The checked NETWORK total at 29c45ad was 19,104,951 including 134,871 for the increment.

## Mapped finality and recovery

All 39 tests in the ten signed suites passed. The mapped clock uses hourly slots. The 300,791-byte history has SHA-256 `c597dd22124cef4c0eb11a6899879faa92050f509b1224cfae7144587e7abe52`. The independent reader and Solidity agree on newly finalized heights 2, 4, 6, 8, 10, 22, 24 and 26 at heads 10, 12, 14, 16, 18, 30, 32 and 34. Height 4 remains ineligible when justified at head 8. At head 29 the last finalized height is still 10, a peak lag of 19 hours after first progress. The fixture normally adds 12 seconds to model delivery. The full 34 relays use 93,672 calldata bytes and an estimated 28,534,891 gas. Reopening the roster at slot 24 adds 2,500 bytes and 562,531 gas. Both totals exclude initial roster setup. The history claim alone uses 3,044 bytes and 68,515 callee gas. Its 12 preceding relays use 34,480 calldata bytes. Each of the 34 relays in the longer run used between 518,827 and 949,164 callee gas.

The [recovery drill](../../tools/r19/reproduce_recovery.py) uses the earlier synthetic receipt ledger. It models relayers as independent readers with no privileged state. It does not restart a live validator.

| Interruption | Observed result |
| --- | --- |
| Before submission | A tentative deposit of 999 without finality fails. The replacement credits one pending unit. |
| After inclusion | Missing receipt nodes and a gap in delivery both fail. A second reader reconstructs the witnesses. |
| Before acknowledgement | 496 units stay pending. A fresh witness releases them once. Both duplicate deposit and repeated acknowledgement fail. |
| Lost cache | Rebuilding from genesis and the canonical events yields the same complete ledger. |
| Stale Ethereum pin | The old pin fails at slot 15,522,208. A same-committee pin finalized in advance at slot 15,409,184 reaches slot 15,409,280. The original pin rejects an unproved substitution. |

One sample generated and encoded 31 deposit witnesses in 27.1 ms with the fixture bootstrap cached. They used 2,792,140 JSON bytes in total, 119,664 at most. The acknowledgement used 60,475 bytes. The first event preceded the final header by 960 slots. Sequential verification and ledger updates took 106.4 ms. This reaches the generator's 32-block limit with the acknowledgement. These local timings exclude transport and consensus.

## Limits and unresolved work

* The checkpoint team owns scaling beyond six entries and the bounded replays of 34, 51 and 59 blocks. The reporter builds a separate all-active roster at the validator schedule's 13,796-key limit. It cycles the twelve synthetic epoch-one weights, uses one distinct public test key per account and sorts by key ID. It computes the validator's weighted Merkle root. The first 9,201 keys exceed two thirds of 861,111. Building the roster took 1.56 s. Its packed rows use 1,683,112 bytes at 122 bytes each. No full-size vote, roster admission or EVM finality was measured.
* The earlier decision replay has a 256-seat limit, 64 messages and a 128 KiB registry limit with at most 512 accounts. The independent reader matched all eight registries, the final tip and both execution events. The twelve-seat replay uses 104,452 calldata bytes per advance, including material from a 94,494-byte certificate. Eight advances add 24 logical checkpoint words and cost an estimated 114,297,032 gas. Both deliveries add two spent IDs and 2,534,003 estimated gas. All normal advances passed the 14.5 million execution guard. An extra run with Forge `--isolate` failed that guard at epoch 2 on both c632e8f and 221d1a7. The calldata hashes and gas figures agreed between revisions in each mode. The second advance succeeded in both modes. Its trace records 12,662,191 gas normally and 14,368,695 under isolation. Intrinsic gas accounts for 1,679,104 of the 1,706,504 difference. The test measures from the caller, including call preparation. Its guard fails after the second call. The replay owner must resolve the difference before treating this as a per-transaction bound.
* The separate 392-key equal-weight signature test measured 250,266,953 internal gas for 262 signatures across 33 calls, and 374,663,234 for all 392 across 50 calls. It establishes no checkpoint authority.
* Relay operators still need committee changes, longer outages, witness retention and independent recovery across both systems. The NETWORK owner still needs finality for the return event. The asset owner needs Ethereum finality and receipt evidence for the checked schedule. The network owner must set fee, delay and data availability budgets before anyone can assess economic readiness.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
