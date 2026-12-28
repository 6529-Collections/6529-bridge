# Rule Set 19 checkpoint replay

**Fixture only.** Solidity and Rust agree on the exact checkpoints in the signed, synthetic histories. The [replay](../../test/r19/CheckpointReplay.sol) implements [ICheckpoints](../../src/r19/ICheckpoints.sol) under the test directory. The local examples require chain 31337. A separate [Sepolia replay](sepolia.md) requires chain 11155111 and pins the ordered roots of 35 blocks from the checked identity history. The [devnet stream](stream.md) uses the same parent and a fixed publisher to select a test branch. This result confers no authority over assets. Consumers of these histories remain fixture tests, as do consumers that use a fixed root directly.

## Reproduce

Use Foundry 1.7.1, Solidity 0.8.37 and the Prague EVM. Run the [tests](../../test/r19/CheckpointReplay.t.sol) from the bridge root.

```sh
forge test --offline -j 2 --match-contract CheckpointReplayTest
forge test --offline -j 2 --match-contract CheckedScheduleReplayTest
forge test --offline -j 2 --match-contract PaidNetworkReplayTest
forge test --offline -j 2 --match-contract CheckedAssetsReplayTest
```

## Checked schedule

The [checked replay](../../test/r19/CheckedScheduleFixture.sol) checks [51 signed blocks](../../fixtures/r19/checked-schedule/history.json) from validator `bd0c6069bf03b4440a83034741d14a91654fd318`. The exporter ran the validator's block application path with 19 schedule entries. The validator reported no schedule faults. The [Solidity tests](../../test/r19/CheckedScheduleReplay.t.sol) rebuild the schedule commitment from those entries. This local profile uses a 24-day activity window and a 30-day lease.

The starting assumptions include the parent root and RANDAO mix at slot 120, height 7, the justified point at epoch 1, the initial active roster and the schedule. The EVM does not replay the seven earlier blocks. The gap through slot 431 has no votes. Both starting target weights and the justification bits are zero. The first two epochs draw committees from the parent mix. The next block is height 8 at slot 432. Source time follows the slot, while the state proof identifies the height.

| Slot | Height | What Solidity checks |
| --- | --- | --- |
| 433 | 9 | Two identity transactions and their result commitments |
| 440 | 16 | First finalized checkpoint at slot 432, height 8 |
| 464 | 40 | Slot 456, height 32, becomes readable |
| 466 | 42 | Slot 458, height 34, becomes readable |
| 467–472 | 43–48 | Votes stop. Finality reaches epoch 230 at slot 468 and stays there through slot 479 |
| 480 | 56 | Finality advances to epoch 236, height 48 |
| 482 | 58 | Finality advances to epoch 237, height 50 |

The test records the FFG fields it computed at height 32. Only after the checkpoint finalizes can it open the validator's Finality record at key `0x0c1a` with [StateProof](../../src/r19/StateProof.sol). It compares the complete encoded record with those earlier fields, including the retention floor. A proof for height 32 fails at height 34.

The signed header commits to transaction IDs, encoded signature lists and results. The validator computes each transaction ID, checks the transaction signatures and executes each operation. The replay checks the ordered commitments. It does not re-execute transactions.

The roster announcement at slot 468 never becomes an exact accepted checkpoint in this run. For day 20789 alone the replay can continue with unchanged authority. The supplied list must reproduce both the announced root and the preceding day's root under their respective day numbers. The preceding day's first checkpoint must already be final. This keeps the same keys, accounts, flags and weights. A change of authority during a stall remains unsupported.

In an earlier run at the same validator revision, active weight stayed zero on all three days. The schedule and transaction commitments matched and the checkpoint read failed. The SHA-256 of that earlier export was `4b96c15ac470551f99e6a49ad9ab991b3cb9f1dab159049a0578af12df7ab7f0`. The longer activity window and lease in the retained run keep all six keys active. The result depends on those local settings.

## Paid NETWORK schedule

The [NETWORK replay](../../test/r19/PaidNetworkFixture.sol) uses a [separate local schedule](../../fixtures/r19/checked-network/history.json) with the same starting tuple except for the schedule hash. Its 51 blocks include a synthetic Ethereum head at slot 436. The EVM checks the SYSTEM section and the aggregate signature from all six roster keys on the head and empty event commitment. This establishes a native attestation. Ethereum finality remains an assumption. The fixed test sender and nonce determine the replay address independently of the schedule.

The [test](../../test/r19/PaidNetworkReplay.t.sol) checks that slot 442 remains unreadable through slot 449. At slot 450 it checks the finalized outbox commitment against the sole CALL entry ID.

## Asset schedule

The [asset replay](../../test/r19/CheckedAssetsFixture.sol) checks [59 signed blocks](../../fixtures/r19/checked-assets/history.json). It pins two schedule roots. The first covers the original 19 entries. The second includes the additional Rule Set 19 entry that sets the bridge parameters at slot 456. The [tests](../../test/r19/CheckedAssetsReplay.t.sol) recompute both roots and reject the earlier root at the transition.

All six validators sign each of five synthetic Ethereum heads. Three heads have events. The EVM recomputes each list of events from the next block, including topics and data, and compares its root with the signed one. Lines 1, 3 and 4 use synthetic accounts with their line number repeated in each address byte. This comparison assumes the supplied Ethereum data. It does not verify Ethereum receipts.

The slot 458 MINT enters a readable checkpoint at slot 466. The slot 472 checkpoint commits to both outbox IDs and becomes readable at slot 480 after the voting pause. The final settlement at slot 482 becomes readable at slot 490. The cumulative outbox still commits to both IDs.

## Mapped schedule

The [loader](../../test/r19/CheckpointFixture.sol) reads [history.json](../../fixtures/r19/finality/history.json) from the exporter for validator `bd0c6069bf03b4440a83034741d14a91654fd318`. The replay starts from constants in the contract. These pin the synthetic network (32 bytes of `07`), anchor, first roster and schedule. The validator test world's genesis label determines the initial RANDAO mix. The starting clock is Unix day 20769, with one hour per slot and two slots per epoch. Each slot has a block.

The test compares the head, both target weights, four justification bits, justified checkpoint and finalized checkpoint after every block. The relay receives none of these expected answers.

| Last block processed | Latest exact checkpoint height | Observation |
| --- | --- | --- |
| 1–9 | None | Justification alone cannot open a checkpoint |
| 10, 12, 14, 16, 18 | 2, 4, 6, 8, 10 respectively | Height 10 commits the next roster |
| 19–29 | 10 | Votes stop for blocks 17–22. The roster changes at 24 |
| 30, 32, 34 | 22, 24, 26 respectively | Finality advances again |

Between these transitions the latest checkpoint stays unchanged. Ancestry alone cannot open a checkpoint. A competing branch and a rollback require separate evidence.

## What the EVM checks

- Rebuild the ordered Merkle sum tree, key IDs and the total, active and first-day weights from the roster. In the mapped history the six-key roster commits to the five-key roster before handover. The replay admits the second list only after the announcing checkpoint finalizes.
- Recompute proposer selection, including the participation window and roster slots. Check RANDAO reveals, mixes and committee shuffles. Verify parent links, the complete context, vote and authorization sections, transaction and result commitments when present, header fields, the 18-word state commitment and each proposal signature.
- Check vote inclusion, the signed head, source, target and roster, and count each active key once per epoch. The fixture uses an entire committee with unit counts voting for the immediate parent, or no vote. The [BLS helper](../../test/r19/CheckpointBls.sol) checks affine witnesses against the compressed keys and signatures and uses SHA-256, modular reduction and the EIP-2537 precompiles. It assumes key registration checked proof of possession. There is no external proof service.
- Apply the strict test `3 × weight > max(2 × X, W − F)` under each target epoch's roster. Shift justification bits and apply the four finalization rules in `chain-exec/src/consensus/ffg.rs` with the prior checkpoints. Signatures by themselves never mark a root final.

`checkpoint(blockRoot)` returns the network, outbox root, height, source time and first Ethereum acceptance time in seconds. `details(blockRoot)` adds the rule version, state commitment, exact native milliseconds and TDH export hash and accumulator. These fields identify export commitments. They prove no individual TDH balance. Unknown roots and networks revert. `finalAt` comes from the first local EVM timestamp when the replay finalizes the block. An interrupted relay can make it much later than source time. Resubmission leaves that timestamp unchanged.

## What still prevents a verified read

The synthetic starting tuple and test keys have no independent network authority. The older mapped history uses a custom test clock. Its schedule hash matches the two encoded entries, but the validator reports an invalid rehearsal profile and 46 registered keys without values. Only that older history seeds application state during execution. A matching signature cannot establish that ordinary transactions produced that state.

A release needs an independently authenticated and recent starting state, an accepted schedule, and evidence of valid execution or an explicit assumption that the voting quorum checked it. The replay checks the signed authorization bytes but does not execute authorization, verify the original registration, or derive the daily roster from source inputs. It follows a single branch. It cannot choose between conflicting branches, recover from a stale pin, or handle empty slots, backups, partial committees or arbitrary bodies. A fresh production history must exercise those rules and the handover under delayed finality. The local test does not set a cost or delay budget.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
