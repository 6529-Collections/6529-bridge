# Authorization of new validator keys

In Trials 02b and 03 the outgoing validators finalized the new roster and its synchronized hash signature (SHS) keys together. Anyone can relay the proofs without a bridge committee or extra signatures. [Trial 01](shs-replay.md) used an external assignment of SHS keys.

## Signers

Both registered trials start at midnight UTC on 20 October 2026, day 20746 on the synthetic clock. Each epoch has eight five-minute slots. The grants list exact key IDs and public keys in roster order starting at index zero. Slot ranges include both ends. Files marked `-02` refer to Trial 02b.

| Trial and grant | UTC date | Slots | Voting weights in roster order |
| --- | --- | --- | --- |
| [02b](../../fixtures/r19/shs/trial-02.abi) | 21 October, day 20747 | 288–351 | 17,000 · 18,000 · 19,000 · 18,500 · 16,500 · 17,500 |
| [03, first day](../../fixtures/r19/shs/day1-03.abi) | 21 October, day 20747 | 288–575 | 18,000 · 17,000 · 19,000 · 16,500 · 17,500 · 18,500 |
| [03, second day](../../fixtures/r19/shs/day2-03.abi) | 22 October, day 20748 | 576–863 | 20,500 · 17,000 · 16,500 · 17,500 · 18,500 |

Each validator used separate [keys](../../test/r19/shs/NativeDuty.sol) for votes, proposals and RANDAO authentication. The duty slot selects the grant. Subtract its first slot to get the signature leaf index. A separate committed opening supplies randomness.

## Key activation

[BlsWindow](../../test/r19/shs/BlsWindow.sol) checked BLS proposals, randomness, votes and finality through block 287. Block 280 established finality for 264, which committed the incoming roster and experimental registration. At slot 288 each history retained its six identities and weights under Rule 2.

[Trial 02b](../../test/r19/shs/TrialDuties.sol) opened the registration at finalized block 264. Its key is `0c28` followed by the four-byte day. It binds the configuration, roster, grants, randomness commitments, row count and slot range. [Trial 03](../../test/r19/shs/RotationDuties.sol) also opened the roster record `0c17` at the same root for each switch.

In [Trial 03 replay](../../test/r19/shs/RotationRelay.t.sol), block 552 committed the next roster and grants. Block 568 recorded 552 as final. The verifier installed the grants at parent 575. Rule 3 began at slot 576. Index 2 left and index 0 gained 2,500. Total weight fell from 106,500 to 90,000.

## Counted votes

Index 5 omitted its vote at slot 311, leaving out 17,500 in 02b and 18,500 in 03. The other five supplied **89,000** and **88,000** respectively. All six were active with no first-day weight. Epoch 38 needed more than 71,000 of 106,500 for justification. At slot 312 the [native finality rules](../../test/r19/native/NativeFfg.sol) finalized block 296. The [02b direct proof](../../test/r19/shs/RegisteredLink.t.sol) needed evidence through 320.

At slot 576 the verifier processed epoch 71 with 90,000 in voting weight before counting the vote from 575. It checked the old grant, seed, source, target and index 3. That key moved to index 2. Its 16,500 counted once toward the previous epoch, bringing it to 106,500. The new index 3 held 17,500. Epoch 72 began with zero credited weight.

## Scope of the tests

Replay checked every signed block and finality record in each projection. Each block has one proposal signature, one RANDAO signature and no transactions. A [separate control](shs-transition.md) tests a BLS vote from 287 arriving at 288. Both projections omit it.

| Signed projection | Slots | Blocks | Votes | Finalized block at last slot |
| --- | --- | --- | --- | --- |
| [02b](../../fixtures/r19/shs/suffix-02.abi) | 288–328 | 41 | 29 | 312 |
| [03](../../fixtures/r19/shs/suffix-03.abi) | 288–616 | 329 | 240 | 600 |

In [02b replay](../../test/r19/shs/Registered.t.sol) and the [03 direct proof](../../test/r19/shs/RotationLink.t.sol), a second relay delivered identical bytes after a low-gas failure. Redelivery failed. The [direct route](rotation-cost.md) reached 592 at slot 616. It relies on honest native voting weight for skipped history.

[StateFacts.value](../../test/r19/state/StateFacts.sol) verified a preloaded raw NIC total of **36 from one rater** at block 296 in 02b and blocks 552 and 584 in 03. A [separate Rule 7 test](../../test/r19/state/StateFactsPositive.t.sol) calls `identity` then `rating` for matter 2 and a zero category at the same root. These [typed readers](state-facts.md) support Rules 6–19. [NativeStanding.nicAtLatest](../../test/r19/native/NativeStanding.sol) accepts only Rules 6 and 7.

Each trial trusts its own genesis and schedule and depends on the BLS prefix. Both assume valid execution on one gapless branch. The tests on local chain 31337 leave fork choice, live key recovery and public activation untested.

## Repeat offline

Run from the root with the [local dependencies](../../README.md).

```sh
forge test --offline -j 2 --match-contract '^(Registered|Rotation|StateFactsPositive).*Test$' --out work/registration-guide-out --cache-path work/registration-guide-cache
python -B -m unittest tools.r19.shs_register_test tools.r19.rotation_prefix_test tools.r19.rotation_frames_test tools.r19.rotation_links_test
```

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
