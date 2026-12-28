# Finalized checkpoints eligible for relay

**On the immediate V1 path, the latest finalized checkpoint is one checkpoint ahead of the evidence.** A local Validator experiment lets the operator opt into the previous checkpoint. The default path still requires the latest one. The adapter cannot select an older record.

## Follow the four blocks

The example uses eight 30-second slots per epoch. The node starts from a pinned synthetic genesis. The destination starts at that genesis as well.

| Native block | What the node knows |
| --- | --- |
| E at slot 48 | The state the application wants. This block still needs finality. |
| C at slot 56 | The next checkpoint candidate. |
| T at slot 64 | Native state first records E as final. The node saves E. |
| H at slot 72 | The node has the votes for T and sees C as final. |

The Ethereum [verifier](../../test/r19/compact/ClockLink.sol) checks the evidence for E. The [operator](../../tools/r19/clock_operator.py) also compares E with a locally saved record. The host independently verifies that the block after E has E as its parent and belongs to C's transaction history. The zero-based index is E's height. The proof still works when the successor block contains no transactions.

[Checking the pair](../../tools/r19/clock_pair.py) requires an independently authenticated C. An ancestry proof by itself says nothing about C's finality. The local node also needs T and H on the executed branch, the right roster and the native weight checks. The destination must be able to reach E from its own accepted checkpoint. These are separate checks.

## What the replay found

The five closed trials used 300-second slots. All 2,413 locally eligible updates were one finalized epoch behind at H. The Validator replay and the [bridge selection test](../../tools/r19/compact_walk.py) agreed on all 2,413. Neither reader accepted a replacement roster on its own say-so.

| Trial | Native finalizations | Eligible local pairs | Reachable from genesis |
| --- | ---: | ---: | ---: |
| proofcandidate | 613 | 575 | 575 |
| proofnic | 613 | 578 | 578 |
| prooflive | 613 | 578 | 578 |
| proofturn | 361 | 301 | 8 |
| proofshift | 421 | 381 | 87 |
| Total | 2,621 | 2,413 | 1,826 |

Both trials with [gaps in roster authorization](shift.md) stop at the last reachable checkpoint. A longer age allowance cannot fill either gap.

The [closed pair](../../fixtures/r19/compact/empty-start.json) from proofturn illustrates a missing block at the first slot of C's epoch. E is at height 379, slot 432. The next epoch starts at slot 440. C points to the actual block at height 386, slot 439. The gap is 35 minutes on this schedule. The operator must still allow a full 40-minute epoch. E, T and H need their actual start blocks. This local pair was beyond the earlier gap in roster authorization.

## Limits on a simulated attempt

The local Validator source at `8317b018` adds a test feature `node-ui/compact-lab`. Only a local host that explicitly supplies `AllowPrevious` can use this path. The node observes durable records, checks local support twice and rereads the destination. After a restart it must reconstruct the local history or wait for two observations. The integration uses chain 31337 and a separate test account.

On the 30-second schedule the local limit on the distance from E to C is 240 seconds. The example allows 90 seconds since H. At H plus 60 seconds, E is already **13 minutes old**. The age of E, the age of H, the expiry of a spending quote and an application’s freshness requirement each answer a different question. Ethereum finality adds more time.

The [callback protocol](operator-wire.md) uses two observations of the same terms. Approval of the first quote alone cannot start submission. An operator reserves the full spending limit. A missing receipt keeps the reservation outstanding. The [tests](../../tools/r19/clock_operator_test.py) run on fresh local chains with no RPC, key or target override.

The separate Validator application trial exercised 16 cases on the same signed prefix. Delivery stopped when the operator disabled relaying or changed policy, the node closed or advanced, the quote expired or another operator won. Withholding the receipt left the reservation in place through restart. On independent copies, the application reconciled each withheld receipt after ten seconds and again after a simulated day. Each copy recorded the charge once, preserved the disabled setting and sent nothing further. The standard Validator build does not automatically relay.

## Cost of publishing block 48

The [fixed example](../../fixtures/r19/compact/operator.abi) contains 38,848 bytes. The SDK checked the same direct call as the operator. It advanced from genesis to E. C remained a local input. Repeating the same update failed.

The direct call used 7,012,022 gas and 33,668 calldata bytes. The [clock tests](../../tools/r19/clock_cost_test.py) also check a late submission and two relayers submitting the same proof.

## Repeat the comparison

Use the repository's Python environment, Foundry 1.7.1 and cached Solidity 0.8.37. Run these commands from the repository root.

```sh
forge build --offline --no-cache -j 2 --out work/operator-clock-out --cache-path work/operator-clock-compiler test/r19/compact/ClockLink.sol
python -B -m unittest -v tools.r19.clock_operator_test tools.r19.clock_cost_test
python -B -m tools.r19.clock_cost
```

With separate copies of the signed [compact export](native-stream.md) and the closed proofturn rows and openings, compare the fixture bytes.

```sh
python -B -m tools.r19.clock_pair "$CLOCK_EXPORT"
python -B -m tools.r19.clock_pair "$TURN_ROWS" --turn-openings "$TURN_OPENINGS"
```

The fixed 30-second example selects one specific pair and requires exact starts for both records. The second command checks a different archived profile with an empty boundary. Neither command contacts a signer or selects a target for a running node.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
