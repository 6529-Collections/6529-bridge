# Signed identity history on a checked Rule Set 19 schedule

The identity trial uses a local schedule with 19 rule versions. The [NETWORK vote](network.md) and [asset](assets.md) trials adapt that setup for different applications. Check each result against its own schedule and block history.

Run `python checked_schedule/rebuild.py CHECKOUT` with a clean, disposable copy of [the validator](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318) and its dependencies cached. The command runs [the Rust tests](export.rs) offline and compares the active run with [history.json](../fixtures/r19/checked-schedule/history.json).

## What the validator checked

The tests use the validator's local network of 32 bytes set to 7. The clock starts on UTC day 20,769. Each slot lasts one hour, each epoch two slots and the vote deadline 120 seconds. The roster fixes at noon. Each UTC day opens the next rule version through 19. Version 6 commits to an empty identities file. Version 13 uses the validator's synthetic Ethereum start. No Ethereum events or asset lines enter this history.

Both runs decode all 19 schedule entries and pass `Schedule::rule19_devnet` and `check()`. The ordinary schedule constructor rejects the same entries. This local rehearsal establishes no network activation. A reader must pin the rehearsal profile as well as the schedule root. Keep this history separate from the shorter test clock with mapped rules.

Six synthetic wallets authorize one BLS key each. The validator constructs the genesis anchor and applies blocks at slots 2, 3, 4, 30, 54, 78 and 120. The first four daily TDH inputs give each wallet 90,000 TDH. The validator processes the empty identity import and pays validator rewards. The wallets use those balances for transaction fees. The last TDH input covers day 20,772. It cannot establish current standing on day 20,788.

After 311 missed slots, rule 19 starts at slot 432, height 8. The Rust test builds and signs all 51 blocks through slot 482 and runs the validator's copy and block checks on their bytes. A reader starting at rule 19 must trust or reproduce the preceding seven blocks, the prior FFG state and the first roster. The field `anchorRoot` names the parent at slot 120. The separate `genesisRoot` names the genesis anchor.

## What finalized

Two signed identity creations at height 9 establish separate principals. The second rates the first. Heights 10 and 11 set NIC to 31 and REP in the Offline category to 17. Height 33 reduces NIC to 30.

| Snapshot height | Slot | Epoch | NIC | Total REP | First head height recording finality |
| --- | --- | --- | --- | --- | --- |
| 32 | 456 | 228 | 31 | 17 | 40 |
| 34 | 458 | 229 | 30 | 17 | 42 |

Both snapshots include StateProof v1 bytes for the bindings, principal records, totals, an absent address, finality, Meta and TdhDay. The tests check each proof against its block root and reject its parent root. They then compare each snapshot root with the checkpoint the validator finalizes.

At heights 9 and 10, votes count toward epoch 216. Height 16 first records its finality. Blocks at slots 467 through 472 omit votes. Finality stays at epoch 230 from slots 468 through 479 and advances to 236 at slot 480.

## Why the first run stalled

The one-day activity window and seven-day lease left the carried roster with zero active weight after the gap. In `chain-exec/src/consensus/roster.rs` the KEPT rule preserves the previous flags and active weight. In `consensus/votes.rs`, `ffg_weight` gives inactive entries zero weight. The heads advanced through height 58 with no new finalized checkpoint. The negative test repeats that run. Its initial JSON had SHA-256 `4b96c15ac470551f99e6a49ad9ab991b3cb9f1dab159049a0578af12df7ab7f0`.

The successful run sets `activeWindowMs` to 24 days and `leaseMs` to 30 days in the first schedule entry. This changes genesis and every descendant. All three rule 19 rosters carry forward the same six active members, with W and X equal to 540,000 and F equal to zero. This tests daily roster commitments without a membership change. The saved history has SHA-256 `fa809348d657460af37e13410ceea04925853949c3ab87f4c1392837c87163bd`.
