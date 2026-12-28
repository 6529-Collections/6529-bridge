# Reusing ordered proposer accounts

The key digest alone cannot establish that a key still belongs to the same account. The [four-seat control](FourSeats.sol) moves one key to another seat's account while preserving every key, position and weight. The ordinary weight cache opens successfully under version one. Reconstructing the roster root then refuses the old account order. The proposed pair digest catches the change at opening.

In these local Prague measurements the pair format saved **23.19% to 24.99%** when each method had its prior digest available. When both methods had to derive that digest from previously authenticated pages, the pair format saved **13.10% to 13.94%**.

## Evidence and limits

The [runner](__main__.py) uses the pinned predecessor programs and the sealed synthetic 05, 06 and 07 archives. It replays the existing signed path from genesis to the finalized checkpoint at height 264, reads the authorized day 20747 root and retains the signed successor at 287. It first completes the original 128-seat replacement pages to measure the reference. Then it restores a local snapshot taken before the first successor opening. Each branch starts with the old day 20746 list installed, the new root authorized and zero new pages. Each branch verifies those conditions again.

These archives **predate 0c29**. The [v1 fixture](../r20_weights/Projection.sol) and [v2 fixture](PairProjection.sol) model immutable authenticated tables. The runner independently checks both versions against the [ordered projections](../r20_bindings/README.md), both signed roster roots and every replacement weight. The experiment establishes the cost of using the projected records. It cannot establish their native adoption, signatures, activation or the cost of authenticating them. Both versions would require independently verified records that cannot change once authorized tied to those same roots and a pinned application, bootstrap and code. No caller supplies a root, list page address or mode during the update.

## Checks

1. A caller opens day 20747 with exactly nine bytes per position, a big-endian uint64 weight and one flag byte. Both ordinary paths use unchanged [R20Weights](../r20_weights/R20Weights.sol) bytecode. It checks digest and count continuity, verifies the new row digest and flags, recomputes W, X and F, and keeps the validated rows. The provider's first digest is over ordered compressed 48-byte public keys for v1. For v2 it is over the concatenation of each compressed key and its 32-byte account in the same native order.
2. A different caller submits [bind()](AccountBinding.sol). In v1 it reads each verified old key ID and account from the original immutable SeatBook pages. It rehashes every native 0c17 roster leaf with its new weight and flags, combines paired hashes and sums, and promotes an unpaired last node unchanged. It checks the final sum and compares the native root over day, count, top, W, X and F with the authorized root. In v2 it requires the provider's pair schema, the two matching authorized roots and the successful equal-pair opening. Both methods publish the same `boundRoot`.
3. A proposer consumer must require a matching nonzero `boundRoot` before reusing account order. The consumer must still apply the new weights and the native eligibility and duty rules. A mismatch requires fresh list verification. This experiment neither runs the successor election nor prices verification of a changed list.

Where the prior digest is missing, a separate caller first runs `bindLegacy()`. The original [legacy reader](../r20_weights/R20LegacyWeights.sol) reconstructs the compressed public keys and checks each key ID. The [test derivation](build.py) expands each digest input row to 80 bytes by appending its verified account. It leaves key recovery and the earlier verifier untouched. These adapters depend on this specific predecessor's 169-byte row layout, page sizes and creation order. The v1 legacy path prices separate key recovery and account reconstruction. The measurements exclude a fused implementation.

## Local receipts

All successful comparisons use fresh local Prague chain 31337 trials with a 16 million gas allowance per zero-value transaction. Gas includes transaction input and persistent state. The following totals exclude deployments, opening the old roster and the common finality path. Prices for the two projected providers include their actual call overhead. The pair projection delegates weight lookups to the v1 fixture.

### Both previous digests available

Each total covers opening plus binding. The input is identical for the two methods, including a four-byte binding call. The whole 4,096-leaf reduction fits in one binding transaction.

| Seats | v1 open | v1 bind | v1 total | v2 open | v2 bind | v2 total | Input bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 2,536,812 | 863,619 | 3,400,431 | 2,541,430 | 70,562 | 2,611,992 | 9,128 |
| 2,000 | 4,969,266 | 1,677,375 | 6,646,641 | 4,973,884 | 70,650 | 5,044,534 | 18,120 |
| 4,096 | 10,122,448 | 3,472,882 | 13,595,330 | 10,127,066 | 70,483 | 10,197,549 | 36,968 |

### Neither previous digest available

Each total includes recovery, opening and binding. Input increases by four bytes. The old reference opens 128-seat pages with eight bytes per weight, active flags fixed and a native Merkle-sum proof on each call. Its 8, 16 and 32 calls used 10,848, 22,208 and 46,208 input bytes respectively. Its restrictions on flags and roster layout differ from the projected table readers.

| Seats | v1 recovery | v1 total | v2 recovery | v2 total | Input bytes | Old reference gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1,006,856 | 4,410,896 | 1,181,405 | 3,795,913 | 9,132 | 5,538,903 |
| 2,000 | 2,048,336 | 8,698,532 | 2,444,440 | 7,491,436 | 18,124 | 11,025,342 |
| 4,096 | 4,614,053 | 18,212,915 | 5,627,007 | 15,826,995 | 36,972 | 22,453,586 |

### Separate setup gas

These figures include the stand-in providers, weight reader and binding contract. Version two also deploys the v1 fixture for the shared weight lookup.

| Seats | v1 | v2 | v1 with recovery | v2 with recovery |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 1,653,904 | 1,878,164 | 2,005,166 | 2,232,328 |
| 2,000 | 1,653,948 | 1,878,242 | 2,005,232 | 2,232,428 |
| 4,096 | 1,653,976 | 1,878,288 | 2,005,270 | 2,232,484 |

### Moved account

The separate synthetic four-seat control uses the [changed-account example](../r20_bindings/examples.py). It models the verified ID and account offsets only. For v1 the successful weight opening cost 119,177 gas and the refused binding cost 48,946 gas, totaling 168,123 gas and 168 input bytes. The v2 opening refused at 31,423 gas and 164 bytes. Both kept `boundRoot` at zero. These figures measure only refusal on four positions. The [tests](AccountBinding.t.sol) also reject swapped old IDs, reading v1 as v2, and repeated binding.

## Reproduce offline

Use the [repository dependencies](../../requirements-ci.lock), cached Solidity 0.8.37, Foundry 1.7.1, the existing predecessor checkout and the matching reweight builds. The [original dependency inventory](../r20_weights/reference.json) pins the imported predecessor files and installed program hashes. The [archive inventory](../r20_list/archives.json) pins the ordered inputs. The predecessor checks the signed archive and matching height-279 companion. Each run checks [compiled fingerprints](build.json) and reproduces the baseline artifacts.

Run from the Rule 20 checkout. Supply the earlier checkout as `REF`, each existing reweight build's `work/foundry-out` as `OUT`, the corresponding sealed archive and opening companion, and a fresh external work directory.

```sh
python -B -m research.r20_account_cost "$REF" "$OUT05" "$ARCHIVE05" "$COMPANION05" 1000 "$WORK05"
python -B -m research.r20_account_cost "$REF" "$OUT06" "$ARCHIVE06" "$COMPANION06" 2000 "$WORK06"
python -B -m research.r20_account_cost "$REF" "$OUT07" "$ARCHIVE07" "$COMPANION07" 4096 "$WORK07"
```

Each run writes `prices.json` with per-operation totals and runtime hashes and `receipts.json` with separate local branches. Receipts share a common signed predecessor. Each restored branch is an alternative history, so their costs must be compared individually.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
