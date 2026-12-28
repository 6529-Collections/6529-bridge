# Race two relays on a local verifier

Run the commands below from the repository root after the [verifier setup](README.md#run-locally). They need only the pinned proof packets and a disposable local Anvil chain.

```sh
python -B -m research.indexed.state_machine choice --seed 0x6529
python -B -m research.indexed.state_machine cached --seed 0x6529
```

The [campaign](state_machine.py) runs each route twice, first with the given seed and then with the next integer. To reproduce a failure, use the printed seed and add `--runs 1`. The seed changes which actors send calls, the order of competing requests and which report bit changes. Every run checks the same successful heights and refusal cases.

| Profile | Accepted heights per route | What changes |
| --- | --- | --- |
| choice | 288 → 296 → 304, 288 → 304, 296 → 304 | Competing requests can share a parent or need a previously recorded proof frame. |
| cached | 296 → 304 | The verifier loads more program data at setup. |

## What to check

* **Before preparation** the head is empty. A confirmation without the matching pending request must fail.
* **While pending** the record is available for another sender to finish. Repeated requests, a changed report and an empty proof must leave the accepted state and pending IDs unchanged.
* **At the clock boundary** a good proof fails one second early. A changed proof fails at the exact second. An application request for the wrong root rolls back confirmation and emits no event. The test restores the local snapshot and confirms the valid packet at the first eligible second.
* **After confirmation** the depth advances once. The event names the actual sender. A duplicate call cannot move the head. The original publication time for every earlier root stays available.

The test reconstructs the claim from the pinned confirmation packet and checks the published state after every action. It compares all twelve fields returned by `latest()`, the accepted ID, seat table, weight hash, depth, publication times and the pending IDs tracked by this campaign.

## When another relay wins

Both 288 and 296 can be prepared against the initial parent. If 288 wins, the earlier 296 request stays in the pending mapping. Its ID binds it to the old parent, so it cannot finish. A relay can prepare 296 again against 288. Repeating the original frame registration fails with `AlreadyRecorded()`. Keep the fresh parent and native evidence, omit only the stored frame and its inclusion proof, and supply the full confirmation proof. The campaign checks the equivalent recovery at 304.

These tests order competing calls on one local chain. They do not simulate a public mempool or establish prior native finality at 264. They use existing synthetic proofs and do not measure payouts or proving time.

[Research index](../README.md)
