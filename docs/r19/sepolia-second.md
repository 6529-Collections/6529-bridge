# The same Sepolia observation after two committee changes

The [offline reader](../../ethproof/sepolia_second.py) verified the same ten storage values in two Sepolia snapshots exactly eight hours apart. At **02:03:00 UTC on 24 December 2026**, execution block **12,400,025** still held the checkpoint for synthetic 6529chain height 1,855 and the NativeStatus digest from the [original trial](native-status.md).

The native observation still dates from 26 October 2026 at 10:40 UTC. A later Ethereum block cannot refresh it. Matching snapshots leave the intervening states untested. This read required no transaction or payment.

## How to check the result

From the repository root with the [Python dependencies](../../README.md) installed, run both checks offline.

```sh
python -B -m ethproof.sepolia_second
python -B -m unittest ethproof.test_sepolia_second
```

The [committee verifier](../../ethproof/sepolia_rotation.py) starts at the original trusted beacon root `0x4e16b15bb3edb9ac4efb92a9c2de9e863358d890adc5ba08eff627f1c07714e0` at slot 11,845,632 in period 1446. The period 1446 update authenticates the period 1447 committee. The period 1447 update authenticates the period 1448 committee. The new finality update supplies no keys.

| Observation | Value |
| --- | --- |
| Signature slot | 11,862,101 |
| Participating seats | 479 of 512 |
| Attested slot | 11,862,100 |
| Finalized beacon slot | 11,862,016 |
| Beacon root | `0x23978475fc67e5d89d479366fc350dbd4bbb268ba268b35bf3d5a41bd19803d5` |
| Execution slot | 11,862,015 |
| Execution hash | `0x44b9c5a7e6b5708c1334ad79581e433a4fff715656c601c2fd2d0f02bf533a08` |
| Execution state root | `0x3ec8c1b6872ef261f35d7e9ad1b6db111d7d25cd93756407efd9cb5f6d06df69` |

All three beacon slots fall in period 1448. The finalized header is the first of that period. Its Gloas branch identifies the parent execution hash, so the execution slot falls one slot before the boundary.

The reader reconstructs the Amsterdam header to obtain the state root. It opens both contract accounts under that root and checks their runtime hashes. It then reads slots 22 through 30 of SepoliaNativeReplay and slot zero of NativeStatus. All ten words match the [earlier proof](../../ethproof/sepolia_status.py) at block 12,397,772. The observer digest is `0x0830b615d64bc859cf4bc45f29e102c61fd64c264247942cf30fa58ab7820532`.

## What the capture contains

PublicNode supplied the Gloas finality update, the execution header through `eth_getBlockByHash` and both `eth_getProof` responses for that canonical block hash. The [saved witness](../../ethproof/sepolia-rotation/period-1448.rlp.gz) contains only the update, header and twelve trie paths. Its SHA-256 is `6fa4f5c12d65808b271e0530eccae7f24de4421a411303c1536a27628fde6d3e`. The capture clock bounds verification at slot 11,862,101. The data cannot establish when another observer first learned of finality.

The [tests](../../ethproof/test_sepolia_second.py) reject missing committee evidence, an early clock, replay, insufficient participation, altered finality and execution data, misplaced paths, different runtime hashes and changed stored values. The reader depends on the original trusted checkpoint, Ethereum consensus, the sync committees and valid execution. It grants no authority over assets.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
