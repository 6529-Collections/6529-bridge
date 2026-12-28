# Cost of a six-to-five validator change

Both routes verified the same three finalized checkpoints in synthetic Trial 03. Switching from [full replay](../../test/r19/shs/RotationRelay.sol) to the [direct verifier](../../test/r19/shs/RotationLink.sol) saved **89.7%** of update gas through height **592**. Including setup and two NIC reads, the saving fell to **34.4%**. The direct route needed evidence eight slots later for each of the last two results.

## What the receipts cover

Each run started two fresh local Prague chains with ID 31337. Gas includes transaction input. Bytes count calldata or creation code with arguments.

| Step | Replay gas | Direct gas | Replay bytes | Direct bytes |
| --- | ---: | ---: | ---: | ---: |
| BLS deployment, rosters and 287 signed blocks | 193,678,526 | 193,678,526 | 712,548 | 712,548 |
| SHS signature verifier and roster cache | 2,085,608 | 2,085,608 | 9,466 | 9,466 |
| Route contracts, reader and first SHS enrollment | 15,938,582 | 18,019,624 | 66,861 | 77,060 |
| 264 to 552 | 118,782,538 | 3,681,630 | 2,307,984 | 73,348 |
| 552 to 584, including the new roster | 13,524,840 | 6,907,437 | 202,996 | 95,972 |
| 584 to 592 | 3,112,405 | 3,373,823 | 62,468 | 83,460 |
| Raw NIC reads at 552 and 584 | 142,612 | 133,234 | 2,056 | 2,056 |
| **Total** | **347,265,111** | **227,879,882** | **3,364,379** | **1,053,910** |

The three update rows cost 135,419,783 gas across 42 replay transactions and 13,962,890 gas across three direct transactions. Replay paid 3,360,073 gas to install the second roster separately. The direct update installed it atomically. Most savings came from the long first interval. The last direct update cost **261,418 more gas** than replay.

For each update another account simulated the same bytes. Retrying the three accepted direct updates reverted and cost 2,641,330, 3,338,930 and 2,955,960 gas at the calldata floor. Both routes rejected the old NIC proof at 584. The table excludes deliberate failures and replay's extra advance to 600, which cost 3,156,880 gas.

## Evidence used at the handover

Starting from the [pinned BLS history](../../tools/r19/rotation_prefix.py), the verifier checked that finalized block 264 authorized the first SHS roster and role keys. The six validators then finalized 552 under the old weights. The direct proof stopped at 575 before any new-day duty. At 576 the roster dropped one key and raised another weight by 2,500. Total weight fell from 106,500 to 90,000. The vote cast at 575 and included at 576 kept its old weight of 16,500. Replay also verified an earlier missing voter at slot 311. The remaining 88,000 of 106,500 still justified that epoch.

Both routes accepted independent relays without a second signing group. Native voters supplied the authority. The direct route relies on sufficient honest native voting weight validating skipped history. Both routes assume a single gapless branch with idle transactions, a scripted roster change and a trusted starting pin. The BLS prefix remains part of the trust assumptions. The [reader](../../test/r19/state/StateFacts.sol) verified a preloaded NIC total of 36 from one rater at both roots. This trial leaves new ratings and competing histories untested.

## Update duration

Both routes used evidence through slot 575 for height 552. For 584 and 592, replay used slots 600 and 608. Direct proofs used 608 and 616. Eight slots equal **40 minutes on the synthetic five-minute clock**.

Across four runs the accepted updates took 343–347 ms for replay simulations and 936–939 ms from local submissions to receipts, summed across calls. Direct totals were 32–33 ms and 67–68 ms. Each simulation timer includes both senders' local calls. The receipt timer includes polling. These measurements exclude evidence construction, source waits and public Ethereum inclusion and finality.

## Repeat locally

Use the [repository setup](../../README.md) and run from the root. The fixture tests use only the checked files.

```sh
forge test --offline -j 2 --match-path 'test/r19/shs/Rotation*.t.sol' --out work/rotation-cost-tests --cache-path work/rotation-cost-cache
python -B -m unittest tools.r19.rotation_cost_test tools.r19.rotation_frames_test tools.r19.rotation_links_test tools.r19.rotation_prefix_test
```

The [receipt runner](../../tools/r19/rotation_cost.py) also requires the original synthetic export directory `rotate-03`. Keep its [old inputs](../../tools/r19/rotation_prefix.py) and [signed continuation](../../tools/r19/rotation_frames.py) together. The runner checks their frozen digests and requires a fresh output path.

```sh
forge build --offline -j 2 --no-cache --out work/rotation-cost-format test/r19/shs/RotationRelay.sol test/r19/state/StateFacts.sol test/r19/shs/RotationLink.sol
python -B -m tools.r19.rotation_cost rotate-03 pair.json --artifacts work/rotation-cost-format --pair
```

Compare `comparison` and each route's `gasByStage`. Local block hashes and elapsed times vary. Rebuilding after formatting produced identical creation and runtime bytecode. All four paired runs agreed on transaction IDs, inputs, events and gas.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
