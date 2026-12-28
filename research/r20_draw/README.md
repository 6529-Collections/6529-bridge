# Weighted primary draws at the roster change

All 24 measured primary selections match the native proposer positions and key IDs at slots 288 through 295. All three ways to batch the eight draws return the same position, key ID and account for each slot as the separate calls. The most economical batch in this sample sorts the eight ranks and scans the weights once.

## What the signed inputs cover

The synthetic history uses Rule 2 throughout epoch 36. Every seat is active and positively weighted. Each key has its own account. The [reader](__main__.py) checks the SHA-256 of each closed suffix against the [frozen pins](../r20_vote_only/__main__.py). It recomputes the eight native header field hashes and roots and checks the parent chain from the authenticated tip at slot 287. It compares the weighted result against the recorded proposer index and the key ID in each header. It also checks the roster and seed mix against the preceding verified window.

The earlier [account comparison](../r20_account_cost/README.md) supplies the signed predecessor, day 20747 authorization, checked order and weight pages. The old window exposes the network and its authenticated epoch 36 seed. Its original day 20747 page calls must still complete before the seed getter responds. The pair binding already closes before those calls. This experiment charges the original pages separately and never reads them for the draw weights.

The signed archives predate 0c29. They establish no native pair digest. The [pair provider](../r20_account_cost/PairProjection.sol) models the proposed v2 record from the independently checked ordered lists. The [calculator](EpochDraw.sol) pins that experiment's bound root, network, seed, weight table and immutable old account pages. Callers cannot choose them. The comparison does not verify the suffix signatures again or grant authority to a successor checkpoint. It measures the cost of drawing once the inputs are available.

## Paid Rule 2 draws

The rank is the native `ChainProposer.v1` hash of network, slot and seed mix, reduced modulo total weight W. Key ID order is already authenticated. The first cumulative weight strictly above the rank wins. The Python calculation and the Solidity implementation both check the result against the archived proposer.

| Seats | Native positions in slot order, starting at zero |
| ---: | --- |
| 1,000 | 451, 191, 177, 320, 998, 813, 580, 212 |
| 2,000 | 1675, 1355, 560, 1004, 1104, 71, 92, 506 |
| 4,096 | 892, 3234, 614, 265, 542, 207, 211, 3960 |

The first column of charges measures a single slot. The next sums all eight independent calls, including that slot. The last three columns each measure one transaction for the entire epoch. They all load the new weights once. Scans repeat a linear search for each rank. Prefix sums build an array of cumulative weights once and binary-search it eight times. Merged ranks sort eight indices, advance a single cursor and restore slot order. Gas depends on where the selected keys occur.

| Seats | Slot 288 | Eight calls | Eight scans | Prefix sums | Merged ranks |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 102,576 | 837,400 | 545,304 | 361,482 | 306,411 |
| 2,000 | 266,948 | 1,256,459 | 887,568 | 651,468 | 472,345 |
| 4,096 | 205,709 | 1,994,297 | 1,367,103 | 1,289,728 | 1,001,046 |

The individual call uses 36 input bytes and the eight separate calls use 288 bytes. The scan and prefix methods each use 36 bytes. The merged method uses four bytes. These local Prague receipts include calldata and execution. The harness used zero-value transactions on chain 31337 with 16 million gas per transaction. It checked the return bytes in simulation from two callers and checked every paid receipt. Deployment, opening, verification of the previous history and use by a later contract are separate.

## Conditional Rule 4 example

The hypothetical roster slot at 289 uses all seats for the account-ordered weighted primary. The backup assumes every key has been seen in the lookback and excludes every key of the primary's account. The [native reference](../../test/r19/native/NativeRoster.sol) defines both rank calculations. No such Rule 4 draw is asserted for this signed Rule 2 history. These costs omit proof of prior participation and backup timing.

The caller can submit a permutation of big-endian uint16 seat indices. The contract requires exactly N in-range entries and a strict increase by account then native key position. Strict order prohibits duplicates, so N entries cover the full list. The caller can pay for this check in each hypothetical draw or bind the checked permutation to an immutable code page once. The latter path still reads the accounts and checks the exclusion on each draw. Preparing the candidate order off chain is outside the charge.

| Seats | Primary | Backup | Fresh check and draw | Bind once | Draw with bound order | First saving |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 672 | 631 | 1,144,650 | 1,066,343 | 770,149 | 3 |
| 2,000 | 1665 | 1333 | 2,470,008 | 2,063,111 | 1,713,805 | 3 |
| 4,096 | 2701 | 2211 | 4,818,858 | 4,168,345 | 3,262,484 | 3 |

The first saving is the number of repetitions of **this same hypothetical pair of selections** at which one binding plus repeated cached reads costs less than repeating the fresh check. It is a projection from measured receipts. The experiment does not turn eight slots into eight roster slots. Each fresh check and each binding has the same input size of 2,084, 4,068 or 8,260 bytes respectively. A cached call takes four bytes.

The [unit tests](EpochDraw.t.sol) include two keys under one account, no eligible backup, malformed order, equal ranks and zero-weight intervals. The replay rejects wrong lengths, duplicates, swapped order, out-of-range indices, an absent or repeated binding, and slots outside epoch 36.

## Separate setup costs

| Seats | Old signed predecessor | Projected pair setup | Original seed gate | Calculator deployment |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 92,029,857 | 4,490,156 | 5,538,903 | 1,224,625 |
| 2,000 | 165,468,975 | 6,922,776 | 11,025,342 | 1,224,625 |
| 4,096 | 320,114,471 | 12,075,837 | 22,453,586 | 1,224,520 |

The predecessor includes creation, old pages and the signed link. Pair setup includes the fixed projections, reader, guard, opening and binding. The original seed gate is the earlier verifier's own successor list. A test with an independently exposed seed would have a different setup cost.

## Reproduce offline

Use [the repository dependencies](../../requirements-ci.lock), Foundry 1.7.1, cached Solidity 0.8.37, the earlier checkout and the matching reweight builds. The [build](build.py) checks [helper pins](sources.json) and the original binding and page binaries. It also verifies [compiler fingerprints](build.json). The [predecessor inventory](../r20_weights/reference.json) fixes earlier modules and runtime hashes. Source pins normalize CRLF to LF.

Run from the Rule 20 checkout. Use the previous checkout as `REF`, the original build's `work/foundry-out` as each `OUT`, the common parent of the approved archives as `ARCHIVE` and fresh external destinations. The runner reads `seats-05-through-320`, `seats-06`, `seats-07` and `old-openings-279`. Trial 05 uses the closed copy for both the predecessor and the suffix ending at 320.

```sh
python -B -m research.r20_draw "$REF" "$OUT05" "$ARCHIVE" 1000 "$WORK05"
python -B -m research.r20_draw "$REF" "$OUT06" "$ARCHIVE" 2000 "$WORK06"
python -B -m research.r20_draw "$REF" "$OUT07" "$ARCHIVE" 4096 "$WORK07"
```

Each run produces `prices.json` with the installed code hashes, context, positions and bills, plus `receipts.json` for the full sequence. No remote endpoint or signing material is required.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
