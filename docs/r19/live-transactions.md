# Check three ratings against one checkpoint

The [transaction test](../../test/r19/state/LiveTransactions.t.sol) uses the same [CompactLink evidence](../../fixtures/r19/state/prooflive-link.abi) as the state readers. The name `prooflive` identifies a frozen synthetic trial. The test runs offline.

Starting at height 1743, the test checks that the reader rejects a later proof. It advances once to height 1855, slot 1856, epoch 232. All six openings use that checkpoint. Each transaction has an inclusion proof and a second proof pairing the transaction with its execution result.

| Height | Rating set | Previous version | Fee in native units | Resource units |
| ---: | --- | ---: | ---: | ---: |
| 1767 | NIC 27 | 1439 | 3315200000000000 | 172600 |
| 1804 | REP 17 in `art` | 0 | 4487200000000000 | 245550 |
| 1845 | NIC 36 | 1767 | 3198400000000000 | 165300 |

Each recorded result has code 0 and detail 0. The transaction at height 1845 refers to the first NIC update by its version, 1767. A previous version identifies an earlier write. Proving the earlier value requires a [state proof](state-facts.md) or separate evidence of that write.

## What the reader checks

[NativeTransactionReader](../../test/r19/state/NativeTransaction.sol) takes the transaction ID and its zero-based index from the caller. It checks the block's ancestry against the accepted state's transaction history. It then opens the transaction and signature commitment under the block's body root. A paired proof opens the result for the same ID at the same index under the block's results root.

Require both `hasResult` and `code == 0` before treating a transaction as successfully executed. An inclusion-only proof returns `hasResult == false`. Execution alone proves neither settlement nor the current rating. The native proof generator checks the signed transaction. The EVM test pins the expected transaction IDs, block roots and signature commitments.

This demonstration assumes an independently authenticated starting point, native finality safety and the compact verifier's voter and roster assumptions. It checks one synthetic network and grants no spending authority.

## Reproduce the checks

Run the test from the repository root with the supplied fixtures.

```sh
forge test --offline -j 2 --match-path test/r19/state/LiveTransactions.t.sol
```

Rebuilding the fixture also requires the offline synthetic history, a local Validator checkout containing the pinned revision, and the coordinator's `chain-block/src/history_proof.rs`. The [generator](../../checked_schedule/run_native_opening.py) checks the module's SHA-256 before compiling it into a temporary source archive. Use a fresh output directory. The [input pin](../../fixtures/r19/state/prooflive.pin.json) covers blocks 1 through 1871. These blocks establish the finalized checkpoint at height 1855 in the native replay.

```sh
python -B -m checked_schedule.run_native_opening "$VALIDATOR" "$WORK" "$HISTORY" \
  fixtures/r19/state/prooflive.pin.json "$OUT" --module "$PROOF_MODULE" \
  --transaction 1767:0 --transaction 1804:0 --transaction 1845:0
python -B -m tools.r19.live_transactions "$OUT"
```

The [packer](../../tools/r19/live_transactions.py) checks the rating fields and compares the resulting bytes with the existing [ABI fixture](../../fixtures/r19/state/prooflive-transactions.abi). It refuses to replace a different file.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
