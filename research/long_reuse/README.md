# Reusing prepared handovers after a shorter publication

Publishing day 7 during a 30-day recovery invalidates the original preparation scope. In this offline experiment a later caller restored days 8 through 30 in one call for **402,179 gas**. Repeating the 23 signed handovers on the same verifier cost 144,394,612 gas. The published checkpoint remained at height 2,016 until the ordinary day 30 proof passed. All three runs published the same final checkpoint at height 8,640.

## When the verifier permits reuse

The [slim verifier](../long_slim/README.md) checks the signed handovers and opens both rosters whenever a link spans midnight. It retains each prepared checkpoint, its successor roster root and the scope under which the step passed. A scope commits to the destination chain, contract, bootstrap and entire public checkpoint. Each step originally required the preceding step under that scope or the public predecessor. No sender can replace a step in the current scope.

The [new method](reuse.sol.in) checks four conditions before it restores progress.

1. The caller supplies the current scope. The earlier scope must have committed through the current public day. That day's stored step must still have the earlier scope and the same roster root as the public checkpoint and the verifier's direct authorization. The method excludes a public checkpoint that has already authorized tomorrow.
2. The requested last step still has the earlier scope. Its successor roster root matches the next roster in the supplied state. The contract passes its own published and prepared checkpoints to a [pure helper](ReuseHistory.sol.in). It checks the helper's exact runtime code hash before calling it.
3. [NativeHistory.verify](../../test/r19/state/NativeHistory.sol) authenticates the supplied state against that stored endpoint. The 615-byte proof opens leaf 2,017 at index 2,016 under the transaction history of height 8,616. The parent in the native block context must equal the published block root at height 2,016.
4. Every intervening step must have the earlier scope, the expected day and the roster from its predecessor. The heights and epochs must increase. A partially replaced path fails atomically. Ordinary preparation remains available.

The ancestry proof binds the current block to the last preparation. The original signed verifications establish the handovers, finality and voting weights. This relies on the same native finality safety, honest validation and independently trusted genesis as the underlying verifier. An ancestry proof alone cannot establish finality. The contract checks one new ancestry path and relies on the retained sequence of earlier checks for the intermediate steps.

Success replaces only the scope fields of unpublished steps and emits one `Reused` event. The trace checks every changed storage location and both values. The previous observations, ordered key IDs, authorization range, public checkpoint and freshness inputs remain unchanged. The final caller still has to open the roster, prove descent from height 8,616 and supply the signed day 30 evidence. Only `advance` changes the published state. No policy for rewards, settlement or freshness changes.

## Reproduce the experiment

Use Python 3.12 with the [repository dependencies](../../requirements-ci.lock), Foundry and Anvil 1.7.1 and a cached Solidity 0.8.37. The first command checks the pins, comparison logic and accounting without a history archive.

```sh
python -B -m unittest research.long_reuse.test_reuse
python -B -m research.long_reuse "$WORK" --start "$START" --month "$MONTH"
```

Run from the checkout root. Set `START` and `MONTH` to the [independent synthetic inputs](../long_link/README.md) with 8,952 signed blocks. Choose a new `WORK` directory outside the checkout and both inputs. The runner verifies [source and compiler hashes](build.json), creates three separate local Prague chains with ID 31337 and checks [expected measurements](expected.json). Each run saves receipt records and ordered inputs in the work directory. The receipt digest covers the sender, input hash, input size and gas used for each transaction in block order. The event digest covers the verifier address, topics and data for all successful updates. Both use SHA-256 of UTF-8 JSON with Python's default separators and sorted object keys.

## Caller handoff and controls

Caller A prepares 12 days and previews day 13. Caller B rebuilds the request from public information and delivers days 13 through 30. A's delayed duplicate fails. B previews day 30, then A publishes day 7. B's stale request fails. Changing only its scope also fails. B can recover the earlier scope from the day 30 preparation event.

The experiment compares the original slim verifier with two runs on the new verifier. In one run B repeats the 23 preparations. Once B has prepared day 8 in the current scope, the old suffix cannot replace that work. In the other run B restores the intact suffix. The test checks all 23 unpublished checkpoints. A fresh reader rebuilds the final proof. A delivers that proof with the new scope. The signed evidence matches the earlier preview byte for byte.

The tests refuse missing, truncated and identity proofs, changed parent bytes and proofs for day 6, the unpublished predecessor or an incorrect target. They reject stale or unknown scopes, a different helper, changed state or roster and repeated reuse. They also check the final proof with missing and altered roster data. A mined call with no ancestry used 91,777 gas. One proving height 2,015 used 118,623 gas. Both reverted with empty logs and no verifier storage changes.

## Local Prague receipts

| Measurement | Original slim | New verifier, repeat | New verifier, reuse |
| --- | ---: | ---: | ---: |
| Deployment gas including helpers | 11,557,062 | 12,612,059 | 12,612,059 |
| First 30 preparations | 202,564,745 | 202,600,235 | 202,600,235 |
| Day 7 publication | 6,257,796 | 6,259,024 | 6,259,024 |
| Restore days 8 through 30 | 144,367,403 | 144,394,612 | 402,179 |
| Day 30 publication | 6,249,384 | 6,250,612 | 6,250,612 |
| Successful update gas | 359,439,328 | 359,504,483 | 215,512,050 |
| Successful updates | 55 | 55 | 33 |
| Successful input bytes | 2,306,396 | 2,306,396 | 1,336,356 |
| Largest update gas | 6,783,387 | 6,784,570 | 6,784,570 |

Reuse saved 40.05% of the gas for successful updates on the same verifier. The restoration input fell from 971,420 to 1,380 bytes. All three routes added 728 storage words over the full recovery. Each restoration changed the same 23 existing words. The saving comes from avoiding repeated verification and calldata.

The new verifier cost 9,806,771 gas to deploy. Its ordinary state reader cost 2,074,245 and its separate ancestry reader cost 731,043. The verifier used 48,668 bytes of deployment input and 23,088 bytes of runtime code. The separate reader kept the combined verifier and constructor arguments under the 49,152-byte limit. Including setup, the optimized route saved 142,872,281 gas over the original slim route.

Gas includes intrinsic charges and the calldata floor. The table separates deployment from successful updates. The two losing calls cost another 1,284,430 and 1,190,850 gas on each route. The reuse run cost 230,599,389 gas including setup and both losses, or 230,809,789 including the two extra refusal tests. Each transaction used a 16,000,000 gas allowance.

This result covers the pinned six-key month with 300-second slots and an intact 23-day suffix. Recovery still requires available history and roster preimages. The loop and storage writes grow with the restored interval. A shorter restoration or an intervening fresh preparation can require ordinary preparation for the remaining days. These receipts give no price or transaction limit for another fork, a full year, a larger validator set or a public network.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
