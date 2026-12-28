# When the fifth vote arrives late

Five of the six test Validators kept running after one stopped. The native chain kept finalizing blocks. The [first compact relay](previous.md) stopped updating its Ethereum view at epoch 82 in the four-epoch delivery trial. [DelayedClock](../../test/r19/compact/DelayedClock.sol) accepted epoch 86 from the same genesis using only votes already in signed native blocks. The second relay needed no permission, new certificate or separate quorum.

In the first 900 slots the native reader found 103 finalization records. The [timing comparison](../../research/delay_windows/README.md) found 83 candidates for the first verifier and 95 for this one. Two candidates had the same supporting block. The operator chose the newer one. These are local opportunities. The [receipt sample](../../fixtures/r19/compact/delayed-summary.json) covers ten successful Ethereum updates and ten rejected duplicates on separate runs of a local Prague chain with ID 31337.

## Epoch 86 finality timeline

A slot lasts 30 native seconds. There are eight slots per epoch. The test uses an accelerated wall clock. Slots can be empty, so after the departure a block's height can be lower than its slot.

| Block role | Height | Slot | Native evidence |
| --- | ---: | ---: | --- |
| Selected block E | 688 | 688 | Epoch 86, the only state this call publishes |
| Parent P | 707 | 711 | Both justified epochs are 86. Previous and current weights are 5 and 4. Final epoch is 85. |
| Target T | 708 | 712 | Before adding this block's votes, rule 2 finalizes 86 and justifies 87. |
| Last block before the first opportunity | 713 | 719 | Four votes for T with source 87 count so far. |
| First opportunity | 714 | 720 | Four fails the strict threshold. Duty 719 enters as a previous-epoch vote after the transition. |
| Last block before the second opportunity | 721 | 727 | Previous weight 5 and current weight 4 |
| Supporting block H | 722 | 728 | Epoch 89 is justified. Epoch 87 is now final. |

The contract checks the four native finality rules in order. For this fixture W and X are both 6, F is zero. Weight 4 equals the boundary and fails. Weight 5 passes. The contract counts each key's first participation even when the vote earns zero. Counts inside a signature aggregate affect signature verification. They cannot multiply finality weight.

T itself never became a separate finalized record. Slot 736 was empty. At slot 737 the chain recorded epoch 88 as final. At slot 744 rules 1 and 3 applied in order and the resulting record named epoch 90. The call for 86 publishes neither T nor H. It uses the endorsement of the exact executed T containing the earlier finalization.

The second example publishes epoch 87 at height 695. Its T is at slot 728. At its H, slot 744, both epochs 91 and 92 reach justification in the same step. The verifier checks the actual input weight and bits for 91 even though the resulting justified field already reads 92.

## What Ethereum checks

The constructor checks a fixed genesis preimage, the native anchor and the [opening reader](../../test/r19/compact/DelayOpenings.sol) runtime hash. The starting roster comes from that anchor. The accepted schedule binds 18 rules, days 20746 through 20763 and an epoch-aligned clock. The contract only accepts this local profile. The bootstrap identifier is `0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014`.

1. Check the transaction-history paths from the previously accepted block to E and from E to P. Match the retained checkpoint key too when the native retention window still contains it.
2. Open P's finality, two checkpoint roots, participation and random mixes. Check the native roster against the already authorized root. From rule 3 the proposer calculation can also need five earlier participation records. Key IDs carry participation across roster changes.
3. Check the signed proposal, reveal, body and included votes for every supplied frame from T through H. Start from P and reproduce each epoch transition before adding votes in the entering block. Match the full finality record at each boundary. T must first realize E's exact epoch and root. End at the first successful justification of T.
4. Advance the single public state to E. A next-day commitment in E can authorize the next list. The next list cannot authorize itself. A reader still checks its own application proof against E.

The proof assumes an honest, fully validating voter among the native weight endorsing T. Such voters must check the executed prefix before voting for its target. This compact check does not re-execute the skipped prefix, prove fork choice from scratch or use the last proposer as an authority. The history path establishes ancestry only. The verifier requires exact epoch starts at E and T, T two to four epochs after E, and support one or two epochs after T. It handles a missed supporting boundary using the first actual block of that epoch. All frames and both selected blocks must be on one previously authorized day. The prototype refuses missing handovers, unsupported timing and oversized rosters. The small roster code supports at most 32 keys.

## What the calls cost

All ten updates advanced one contract in sequence. Two callers alternated. Each losing caller replayed the same calldata. Each failed with no logs and no state change. The separate wallet and consolidated identity reads both returned 25,663 TDH on day 20746 for all ten blocks.

| Operation | Gas | Input bytes |
| --- | ---: | ---: |
| Deploy the opening reader and verifier | 11,488,296 | 54,086 |
| First advance from genesis to epoch 86 | 10,527,073 | 50,596 |
| Next advance from 86 to 87 | 9,261,433 | 47,588 |
| Ten successful advances combined | 84,695,528 | 439,144 |
| Ten rejected duplicates combined | 13,242,970 | 439,144 |
| Read both TDH values at epoch 86, estimate | 105,558 | 2,436 |

Deploying the optional application reader used another 2,339,168 gas. The ten updates in the reference run took 3.73 to 120.74 ms each to assemble from the prepared archive. Local simulation and submission took 85.91 to 176.56 ms. These figures exclude the native replay, production network latency and Ethereum finality. The native state was already 1,200 seconds old at H for epoch 86 and 1,440 seconds old for epoch 87.

## Optional relay policy

The [operator example](../../tools/r19/delay_operator.py) uses the same quote, recheck, submission and receipt exchange as the [earlier relay](operator-wire.md). It requires an explicit local choice of E and continuity to the current finalized record C. C is 87 for the first example and 90 for the second. This separate trial permits up to three epochs and 720 seconds between E and C and 90 seconds since H. Those limits do not impose an application expiry or relax the original policy.

Both trials simulate inclusion at H plus 60 seconds on a fresh local chain. Direct calls cost 10,527,073 and 10,543,130 gas.

## Day two with a missing validator

Five of the six test validators continued after one stopped. The old electorate fixed the next roster at slot 2640. The first finalized checkpoint carrying it was at 2648, height 2320. The old voters supported its realization by slot 2688, 96 protocol minutes before activation. The first local relay to submit this evidence spent 9,520,213 gas.

After two empty slots, height 2519 at slot 2882 carried two votes. The first earned 18,453 on the new day and the other earned one on the old day. The same six keys now had total weight 113,464. Evidence for epoch 362 counted 76,504 before the transition at slot 2920. It needed 75,643. The slower path accepted this checkpoint. The older compact verifier stayed at epoch 82 because it had no eligible handover.

The third operator example starts a separate simulation with one caller proving epoch 354 from genesis. Its final state also authorizes day 20747. Another caller uses the stored authorization to advance from height 2477 to 2531 and is already tracking the newer local finalization at height 2539. The direct transaction uses 6,917,126 gas and 36,036 bytes. Its calldata hash matches the observed day-two relay. This measurement excludes the first call.

## Repeat offline

From the repository root with the locked dependencies, cached compiler and Foundry, run the fixed cases. The local operator tests use disposable Anvil accounts. The [SDK example](../../sdk/README.md#follow-a-delayed-endorsement) also produces the update and the two TDH reads.

```sh
forge test --offline -j 2 --match-path test/r19/compact/DelayedClock.t.sol
forge build --offline --no-cache -j 2 --out work/delay-operator-out --cache-path work/delay-operator-cache test/r19/compact/DelayedClock.sol test/r19/compact/DelayOpenings.sol
python -B -m unittest -v tools.r19.delayed_test tools.r19.delay_operator_test research.delay_windows.test_windows
```

Rebuilding the ten receipts also requires the unpublished synthetic archive. Use the closed slot 900 prefix as `PREFIX`, its additional native openings as `OPEN`, the captured TDH records and wallet proofs as `SAMPLES` and `WALLETS`, and a new output location. The prefix pin digest is `06cbe4f2d6bff2d9d86e498b742296575128d447e05681ede8b19b37d90861c5`. The [native exporter](../../research/delay_inputs/__main__.py) uses Validator `756669ad3bce2bfc89af45da0f9fca295fac6674`. The signed history digest and the ordered finalization record digest are in the receipt sample.

```sh
python -B -m tools.r19.delay_pair "$PREFIX/evidence" "$OPEN" 86
python -B -m tools.r19.delay_pair "$PREFIX/evidence" "$OPEN" 87
forge build --offline -j 2 --out work/late-study-out --cache-path work/late-cache test/r19/compact/DelayedClock.sol test/r19/state/StateFacts.sol
python -B -m tools.r19.delayed_cost "$PREFIX/evidence" "$OPEN" work/late-study-out "$OUT" 86 87 90 96 98 100 101 102 103 105 --samples "$SAMPLES" --wallets "$WALLETS"
python -B -m tools.r19.delayed_summary "$PREFIX/verified.json" "$OUT"
```

To reconstruct the third exchange, use the separately closed slot 2928 prefix with pin digest `7700ea7be0a52f3de6780c51b8f3c1d4d5d181bd63d15d6eae13d479d8f166f5`. Run `python -B -m tools.r19.delay_pair "$PREFIX/evidence" "$OPEN" 362` with that prefix and its corresponding native openings. It compares the predecessor proof and the operator package with both frozen files.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
