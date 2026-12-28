# Open transaction history by block height

Two local readers can build ancestry proofs from the same signed block archive without keeping a server or a file per block. The index covers one independently pinned prefix. It ignores later appends. It supports the 30-second stock schedule and signed histories without a transaction section.

## Use the index

Choose the SHA-256 of a closed tip through an independent channel. Use lowercase hexadecimal without a prefix. Give the second reader the index digest from the verified first scan through a trusted channel too. If that digest is unavailable, run the full scan again.

```python
from research.stock_index import Index, Pin

pin = Pin(slot, tip_sha256)
first = Index.open(public, pin, earlier=previous_pins)
digest = first.save(index_path)
second = Index.load(public, pin, index_path, digest)

# A and E are heights. Open A+1, whose context contains A's block root.
path = second.history_for(A, E, end_row["state"])
```

The `earlier` argument defaults to an empty tuple. Supply pins in increasing order to check the cumulative digests and head of each earlier prefix during the same scan. `index_path` must be a new file. The example assumes that the consumer has independently authenticated the end checkpoint and checked the root of the starting block.

For stock6529y use the default profile. The separate stock6529z experiment requires `Pin(slot, tip_sha256, profile="z")` or `--profile z` on the archive command. Each profile has its own input digest, network and ABI start commitment. Even a correct tip digest from the other profile is insufficient. The sealed proofclock comparison still uses its original path and takes no stock profile.

* `history_for(A, E, state)` checks the full state bytes against the signed header commitment, then compares the computed transaction history root with the opened accumulator. Use canonical bytes or the row's hex string. The path matches [Builder.history](../../tools/r19/compact.py).
* `history(A, E, tx_history_acc)` accepts a 32-byte accumulator from an independently checked opening. The two-argument form only builds the path. It leaves the root check to the caller.
* `root(E)` returns the accumulator at height E. `block(h)` returns signed block bytes. `slot(h)` maps height to slot and `at_or_before(slot)` finds the latest real height up to that slot. Genesis is height zero. There is no signed frame at zero.

## Evidence boundary

The [reader](index.py) checks the tip digest, the stock input and bootstrap manifest bindings, cumulative file digests, exact frame offsets and the network and header chain through the selected head. It derives the history leaves from the [encoded context](ce.py). Every lookup of signed block bytes checks the stored block digest. The second reader verifies its saved index digest before use and checks blocks on demand. It avoids scanning the remaining archive.

For stock6529y the preselected SHA-256 of `INPUTS.json` is `f14f6761ea67ea75c4f7cf9ea065ac0eae9a2f8c3c2d0ddc54148699215b6691`. The index also checks the pinned profile and reconstructs the ABI start commitment `781c3cf7321e19de99b3fc0ebb0c1ea1df1d86be516af303febcccf4f9456f86`. The proofclock control uses a separate sealed export.

The index relies on independent native replay to establish correct signatures, body and execution validity, roster changes and finality. A tip need not be final. These checks establish neither authority to choose a chain nor a fresh trust window.

The [tree](tree.py) stores only complete subtrees. An incomplete right edge carries the last node unchanged and folds the remaining subtrees at query time. This preserves historical roots after new blocks arrive. The saved file contains a version, tip digest and byte extent, followed by eight-byte offsets, eight-byte slots, 32-byte block digests and the tree levels from leaves upward. Integers are big-endian. With N signed blocks the index needs under 112 N bytes plus the fixed header. Opening a path takes logarithmic work and reads one successor frame. A full state check also reads the end frame.

## Offline reproduction

From the bridge root use the project Python environment and a fresh output directory outside the checkout for each run. The small unit tests need no archive. The second command takes the closed proofclock prefix with `verified.json`, `archive/blocks` and `evidence`.

```sh
python -B -m unittest -v research.stock_index.test_index
python -B -m research.stock_index "$CONTROL" --prefix "$PREFIX"
```

The [proofclock control](control.json) contains 2,563 signed blocks through slot 2,928. Every historical accumulator matched the exported state. One hundred out-of-order openings from two readers matched the original builder byte for byte. Slot 2,880 resolves to height 2,518 at slot 2,879. The next real block is height 2,519 at slot 2,882. The saved index used 286,983 bytes.

For a stock6529y export, `PUBLIC` contains the signed pack, slot, offset and leaf files, tip manifests and selected state rows. Pass one or more closed tips in order. The command writes `index.bin` and `result.json` under `WORK`. The report lists the heights and hashes of the sampled openings. It also records the scan, save and reload times.

```sh
python -B -m research.stock_index "$WORK" --archive "$PUBLIC" --tip "$S72" --tip "$S2640" --tip "$S2880" --tip "$S2928" --tip "$S2952"
```

Each tip argument uses `SLOT=SHA256`. The archive command compares both readers and independently walks the emitted proof bytes back to the end-state commitment. The [day-one report](day01.json) supplies the five values under `tipPins`. The last pin is `2952=dc97459cd91fb93263d9f6114dfc6bba29ab6932e016760c08d88a7b839d550b`.

The stock run checked all 2,628 possible openings through height 72 against the original encoder. It also checked 66 paths across the sampled heights. The first day had no slot gaps. The signed prefix used 2,437,172 bytes and its saved index used 330,519 bytes. One local scan took 138 ms and the second reader loaded the index in 10 ms. These times exclude proof generation and native replay.

| Start height | Parent height | Target height | Bytes to parent | Bytes to target | Bytes to height 2,880 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2,640 | 2,655 | 2,656 | 423 | 423 | 519 |
| 2,832 | 2,847 | 2,848 | 423 | 423 | 455 |

The table measures ancestry bytes only. It does not establish whether either height qualifies as a finalized handover.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
