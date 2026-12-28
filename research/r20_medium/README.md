# V25 compact BLS replay

This local variant separates a full roster opening from a signed update. Any sender can call `install(day, entries)` after the verifier has authorized that day's root. It verifies the same native sum tree, ordered key IDs, accounts, public points and weights as inline installation. It cannot advance the head or authorize a successor. Another sender can provide the compact proof using an empty current-list field.

## Changes from V24

The [builder](build.py) derives fresh Solidity files from the pinned V24 [generator](../r20_reuse/build.py). Each generated verifier has its own immutable genesis pin and helper runtime checks. It emits version 25. An application bound to version 24 still has to reject version 25. These are separate deployments on disposable Prague chains with ID 31337.

- The roster limit is 64. The stable account permutation uses two words of 32 one-byte positions. A successful same-pair reuse copies both words. The replay compares them with a separate stable sort of the native rows.
- Full-roster participation paths accept at most eight bytes. The preceding and current epochs each have their own 64-bit first-inclusion mask. Each native vote still covers a single shuffled committee of at most eight positions. The verifier maps those positions back to roster indices before counting active stake once. The existing 256-bit proposer mask remains.
- The V25 permit accepts Rule 20 and v2 key-account pairs only. A different account, position or compressed key requires a complete opening. The 18-rule Trial 04 build also restricts the selected slot to 264. Neither its roster fix nor its registration can enable the Rule 20 shortcut.

## Signed controls

| Profile | Finalized updates | Successes including setup | Gas for successes | Refusals | Gas for refusals |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trial 04 | 1 | 7 | 49,043,993 | 13 | 39,293,937 |
| action-c | 22 | 27 | 173,143,589 | 1 | 122,916 |
| turn-d | 23 | 29 | 179,684,007 | 2 | 255,610 |

Each transaction used a 16 million gas allowance and at most 125,000 input bytes. No call carried value. The action-c evidence hashes, roots and support weights matched the V24 archive across all 22 updates. The version change alters the observation commitment. Slot 5736 cost 7,374,934 gas. The new weights cost 406,655 and the two subsequent updates cost 6,051,354 and 5,894,893. This comparison stops at archive publication.

The turn-d change from six seats to five refused reuse at 133,717 gas. A caller installed all five authorized identities for 1,220,817. Another published slot 5768 for 5,801,713. After slot 6024 the identities matched and a stale weight table failed. Correct weights cost 402,377. The next publication at 6056 recorded support of 94,560 out of 118,200.

## Trial 04

The [reader](source.py) checks the [frozen prefix](../seats_prefix/pins.json) and recomputes the epoch 33 to 35 duties. It compares each available current and previous participation opening from heights 279 through 287 against the shuffled groups and active stake. The epoch 34 mask at 279 is `0xefbbbfddffffff7b` in wire order, worth 1,842,500 of 2,064,000. The epoch 35 mask at 287 is `0xfffdfbee6fff7ffd`, worth 1,784,500. Bit 63 enters at 280 for epoch 34 and at 284 for epoch 35.

The compact verifier checked three mix and two checkpoint openings at height 279 alongside the original finality and participation paths. The [sealed companion](source.py) has SHA-256 `23c308a89c87f633af935c43cc4cd588f926af996e2f6c3b05d28dafffe84900`. The old set realized 264 at 280 and signed the complete sequence through 287. Only 264 entered the finalized archive. The old 18-rule calendar remains intact for the next epoch's retention rule. Python checked the registration and incoming roster paths under 264. The contract bound the new list to the next roster root in that finalized state. No SHS verifier or post-activation signer participated in this publication.

| Accepted Trial 04 operation | Receipts | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| Setup including three helpers | 4 | 14,802,455 | 70,123 |
| Install old authorized list | 1 | 13,236,952 | 30,820 |
| Finalize 264 and authorize the successor | 1 | 7,767,622 | 30,788 |
| Install incoming authorized list | 1 | 13,236,964 | 30,820 |
| Total | 7 | 49,043,993 | 162,551 |

The generated verifier runtime is 23,840 bytes. The earlier [full replay](../seats_prefix/README.md) checked all 287 blocks and cost 344,505,386 gas including deployment and both lists. Its registered activation logic has a wider scope. The compact result only checks the predecessor and roster authorization.

Controls rejected installation before authorization, the wrong order around positions 31 and 32, a duplicate installation and two attempts to use a Rule 20 shortcut on the legacy branch. Other refusals covered wrong ancestry, the wrong participation epoch or seed, a substituted endpoint, a missing vote witness, replay after success and short signed suffixes. Stopping at 285 lacks enough support. Stopping at 286 has enough support but violates this verifier's complete-suffix rule. Both failed without advancing or authorizing the next day.

## Reproduction

Set `$Seats04`, `$ActionC` and `$TurnD` to their sealed synthetic directories. Set `$Companion` to the coordinator's matching seats-04 JSON supplement. Start in the review checkout, use a fresh destination outside the checkout and keep the compiler cache and receipts there. The code checks normalized source hashes in [sources.json](sources.json), validates the exact input pins, uses two offline compiler jobs and checks each reference digest in [the runner](__main__.py). The build requires cached Solidity 0.8.37 and Foundry 1.7.1.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.r20_medium.test_medium
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_medium 04 $Seats04 ../finality/r20-medium/04-3 --companion $Companion
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_medium action-c $ActionC ../finality/r20-medium/action-c-3
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_medium turn-d $TurnD ../finality/r20-medium/turn-d-3
```

The compact proof uses the sealed genesis and native finality assumptions. It checks ancestry, authenticated state openings and signed supporting frames. It relies on honest native validation for execution, the roster derivation and key possession. A successful replay gives no authority over real assets.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
