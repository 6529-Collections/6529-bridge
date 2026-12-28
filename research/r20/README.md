# A one-way instruction from the native NETWORK account

This experiment checks whether local Ethereum contracts can follow the existing weighted Validator vote and act on one precise instruction. It uses a synthetic source and a disposable Prague EVM on chain 31337. No currency, token, mainnet route or bridge signing key participates.

## How to inspect the result

Start with the [signed example](../r20_native/action.md). Six synthetic Validators produced 5,840 blocks under a schedule of 20 rules. The first 19 transitions take effect at UTC day boundaries on the test clock. The source charges for creating, approving and executing a NETWORK proposal. Only successful execution creates permission. A repeated execution pays a fee and returns code 8712. It creates no second permission.

At height 5,769 the proof shows that the key is absent. The permission appears at 5,770 and persists through 5,840. A user can present it under either finalized root at 5,776 or 5,800. Both presentations name the same event. The Ethereum [receiver](RecordReceiver.sol) records the exact 32-byte payload once. A successful read of an old record never grants permission to act twice.

1. Independently select the source network, genesis, anchor, validator roster and schedule, then the deployed archive, its runtime digest and bootstrap. The [full replay](../r20_native/README.md) checks the signed history and native finality. The relay has no vote.
2. The [archive](FinalizedArchive.sol) retains a digest of each accepted observation. A reader must match the selected root, height, time, rule, schedule, roster, state and evidence context. A proof must open the exact requested key under that root. Missing evidence fails.
3. The [transaction reader](ArchivedTransaction.sol) distinguishes a transaction in the history from a paired result. The [transaction format](../r20_tx/README.md) binds the signed item. Neither path substitutes for permission under the application state root.
4. The [policy](RecordPolicy.sol) pins NETWORK, the proposal, the policy parameters, the destination chain and receiver, the action type and the exact payload hash. The only allowed effect is a nonzero test record. No external call, payment or asset transfer follows.

## What the source commits

For this trial the nested action has type `0d20 0001`. The application key is `1608` followed by the 32-byte Keccak digest of the raw ASCII domain `6529.Outbound.v1`, the source network, the NETWORK account and the proposal ID, in that order. A new proof or a later checkpoint does not change the identifier. The [280-byte value](action.py) includes the authorization and its interval. Ethereum compares its block time in milliseconds to the issue time and the start, both inclusive, and the end, exclusive. Reject future evidence. The trial has no dynamic revocation. An application requiring revocation must choose a separate policy before using a historical authorization.

For the next UTC day, the native `0c17` roster and the `0c29 0002` record must agree under one old, finalized checkpoint. The [211-byte record](../r20_bindings/README.md) binds the prior roster, activation slot, day, successor root, fixing rule and schedule prefix, signature suite, totals, flags and two ordered digests. Each identity entry includes its compressed public key and account. A separate digest binds weight and eligibility at every position. A single account or key change requires the full list. [This reader](PairHandover.sol) keeps the v2 table separate from the [old test format](Handover.sol).

Check the schedule prefix at the first slot of the fixing epoch. Verify the release and suite again at the UTC switch. Require old authority before the first successor slot, even when a late old vote arrives in that slot. Stop on missing authority. [A second signed history](../r20_native/turn.md) removes one member and later changes all five weights. It uses a different bootstrap and has no user transaction.

## Evidence and limits

| Exercise | Question it answers |
| --- | --- |
| [Portable vectors](examples.json) and [projection](projection.py) | Do independent encoders agree with the contracts on the exact data and rejection cases? |
| [Native component](action_trial.py) | Does the charged handler produce a compatible record under two artificial headers? These fixtures have no native finality. |
| [First signed days](../r20_native/day2.md) | Can a bound list survive six weight changes under earlier synthetic rule versions? |
| [Compact path](../r20_compact/README.md) | Can a relay omit unrelated blocks while checking ancestry, finality and a weighted endorsement? |
| [Late vote](../r20_late/README.md) and [delayed realization](../r20_delayed/README.md) | What later evidence suffices on these particular signed branches? |
| [Action](../r20_native/action.md) and [membership change](../r20_native/turn.md) | Can the full reader reproduce the native result across the signed test schedule? |

The test helpers in [test/r20](../../test/r20) include projections that can supply arbitrary roots. Never wire them to an application as trusted archives. The signed readers still assume a correctly selected anchor, authenticated key ownership, native execution by honest voting weight and one chosen history. The lab does not resolve competing histories, renew an expired trust anchor or authenticate the destination's finality.

## Local checks

Run from the bridge checkout with the locked Python environment, the project Foundry settings and a noninteractive launcher dedicated to this test. Use a new output directory and capture the logs privately. The first two checks use bundled values. The third requires the separately sealed component file with SHA-256 `ee3163c1d6b04b947c1794ddebeecab2e7183d38dd7511f8ad5ccc7233171f27`. Replace `FIXTURE` with that path. The signed replay links above give the distinct profile hashes, commands and proof assumptions for each archive.

```text
forge build --offline -j 2 research/r20 test/r20 --out work/r20-out --cache-path work/r20-cache
python -B -m research.r20.projection work/r20-out work/projection.json
python -B -m research.r20.atomic work/r20-out work/atomic.json
python -B -m research.r20.action_trial FIXTURE --artifacts work/r20-out --output work/component.json
```

[Applications](../rule20.md#applications) · [Research index](../README.md)
