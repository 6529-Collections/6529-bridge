# Using verified v2 identities across two handovers

With previously verified identities, an accepted plan and weight update cost **2,755,909 to 10,368,904 gas** across these three second-day trials. Opening all the keys for the first time was the largest one-time charge. At 4,096 positions it took 32 transactions and 165,367,018 gas.

## Evidence boundary

This experiment runs the actual [PairHandover](../r20/PairHandover.sol) and verifies both 0c29 version two and 0c17 openings against the same accepted old-day state. The [fixed archive](../../test/r20/FixedHistory.sol) precommits the observations at deployment. Its read and storage costs are measured. It supplies no evidence of native finality.

The first transition uses the exact old and new ordered entries and roster records from the sealed synthetic 05, 06 and 07 archives. Those histories predate 0c29. The [v2 codec](../r20_bindings/codec.py) projects their public records onto an illustrative Rule 20 schedule. The fixture contains the two registration leaves. The second transition returns to the original weights on day 20748 under a newly computed roster root. It preserves the same identities. These projections do not approve a new schedule, authorize a vote or establish a checkpoint.

## Consumer contract

[PairWeights](PairWeights.sol) takes five constructor arguments in order.

| Input | Meaning |
| --- | --- |
| `p` | The deployed v2 handover reader |
| `pin` | The independently checked bootstrap digest shared by the reader and book |
| `planCode` | The reader's deployed code hash |
| `b` | An independently verified identity book or a compatible signed-history verifier |
| `verifiedBook` | The book's deployed code hash |

Applications must pin the actual deployments and constructor inputs independently. A relayer supplies no addresses, order or digest when opening a table. The consumer creates its own adapter for the original [weight page implementation](../r20_weights/R20Weights.sol). The adapter requires schema `0x0c290002` and reads only `pairTable(day)` on the handover. The legacy provider and its key-only accessor do not qualify.

- `open(day, rows)` uses either an earlier successful weight opening or the book's `identities(day-1)`. Both paths check the previous roster root from `pairRoots(day)`. The previous identity hash and count must equal the new plan's hash and count.
- `openFresh(day, rows)` requires an independently verified full book for the **current** roster root. Changed accounts or membership require that new evidence. Failure leaves the day unopened and rolls back the fresh-list flag.
- `identities(day)` returns the current roster root, ordered pair digest and count after success. `packed(day)`, `totals(day)` and `row(day,index)` retain their original meanings. Missing tables revert.

An identity is a canonical 48-byte compressed key then a 32-byte account. Keccak covers all such pairs in strict native key ID order. Each separate weight row holds an eight-byte big-endian weight and one flag byte. Allowed flag values are zero for inactive, one for first and two for active. Opening checks the entire weight digest, count and W, X and F. Individual zero weights are valid. This experiment requires positive W and limits lists to 4,096. A stored table does not establish quorum.

## First and changed lists

[PairBook](PairBook.sol) reads both roots directly from the accepted plan. Its `append` call takes the plan day, a flag selecting current or prior, an offset and count, public rows, and a proof. Each call verifies 128 positions or the final remainder. Each position supplies a native 122-byte entry followed by a 96-byte affine key witness. The [existing point check](../../test/r19/CheckpointBls.sol) validates the encoding and subgroup. Native key possession remains a registration responsibility.

The proof contains X and F as two big-endian uint64 values, then the existing sibling digest and uint64 subtotal at each level. An unpaired last node carries unchanged. Every page must reconstruct the same authenticated LT-sum root. Strict key order continues across page edges. Callers alternate while opening the list. Anyone can resume at the published next position. The book exposes identities only after checking all totals and hashing the ordered key and account bytes from its immutable pages.

## Local Prague costs

Every charge below comes from a separate local receipt on chain 31337 or a sum of such receipts. The successful runs used zero value, a 16 million gas allowance and at most 125,000 input bytes per transaction. The caller verified results by simulation before submission. The reported archive charge is the cost to advance the fixed fixture. Native consensus verification, elapsed waiting time and public deployment are outside these totals.

### One-time deployment gas

| Seats | Archive | Handover | Identity book | Weight consumer | Draw harness | Total |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 753,778 | 2,836,343 | 1,385,297 | 1,520,024 | 643,481 | 7,138,923 |
| 2,000 | 753,790 | 2,836,355 | 1,385,273 | 1,520,000 | 643,481 | 7,138,899 |
| 4,096 | 753,802 | 2,836,343 | 1,385,273 | 1,520,000 | 643,481 | 7,138,899 |

### Initial identity list

The list + plan + table column includes the day 20747 plan, verified prior list and weight table. The peak column covers the largest single transaction across both days including deployments.

| Seats | Page calls | List gas | List bytes | List + plan + table gas | Peak gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 8 | 40,361,178 | 221,376 | 43,131,701 | 5,192,851 |
| 2,000 | 16 | 80,687,833 | 443,232 | 85,899,682 | 5,194,223 |
| 4,096 | 32 | 165,367,018 | 908,416 | 175,750,845 | 10,198,203 |

### Day 20747

The plan and table columns cover two transactions. Each plan supplies 2,148 input bytes. The window adds a single batch of eight primary draws. The day adds all 36 batches including that first one. Archive, initial list and deployment charges are separate here.

| Seats | Archive | Plan | Table | Plan + table | Plan + table bytes | Window | With window | All draws | With all draws |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 285,690 | 190,789 | 2,579,734 | 2,770,523 | 11,272 | 359,289 | 3,129,812 | 12,117,297 | 14,887,820 |
| 2,000 | 285,678 | 190,729 | 5,021,120 | 5,211,849 | 20,264 | 524,531 | 5,736,380 | 19,401,702 | 24,613,551 |
| 4,096 | 285,702 | 190,657 | 10,193,170 | 10,383,827 | 39,112 | 1,042,036 | 11,425,863 | 35,513,544 | 45,897,371 |

### Day 20748

The prior weight opening supplies the verified identity digest. No new identity pages are submitted.

| Seats | Archive | Plan | Table | Plan + table | Plan + table bytes | Window | With window | All draws | With all draws |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 103,502 | 170,773 | 2,585,136 | 2,755,909 | 11,272 | 355,154 | 3,111,063 | 11,962,330 | 14,718,239 |
| 2,000 | 103,502 | 170,797 | 5,026,380 | 5,197,177 | 20,264 | 507,847 | 5,705,024 | 19,605,469 | 24,802,646 |
| 4,096 | 103,490 | 170,701 | 10,198,203 | 10,368,904 | 39,112 | 1,043,649 | 11,412,553 | 35,560,598 | 45,929,502 |

### All measured costs

Day one includes all deployments, the initial identity list, archive update, plan, table and 36 batches. Day two includes the next archive update, plan, table and 36 more batches.

| Seats | First day gas | Second day gas | Two-day gas |
| ---: | ---: | ---: | ---: |
| 1,000 | 62,673,611 | 14,821,741 | 77,495,352 |
| 2,000 | 112,725,961 | 24,906,148 | 137,632,109 |
| 4,096 | 218,688,990 | 46,032,992 | 264,721,982 |

## Scheduling scope

[PairDraw](PairDraw.sol) reads the authorized root and digest, checks the chosen identity pages against the verified daily pair hash and count, and uses the opened nine-byte rows. It [sorts eight ranks](../r20_draw/EpochDraw.sol) and walks the weights once. Each batch takes 100 input bytes. All 288 daily positions were computed in 36 transactions, each compared to an independent Python interval sum.

This is a primary draw benchmark for a fully active electorate. It uses Rule 2 key-order selection and 300-second slots. Slots 288 through 295 match the archived header chain, proposer positions and IDs from the [previous draw trial](../r20_draw/README.md). The first seed and preceding head are comparison constants. Other seeds are deterministic illustrations. These calls do not implement Rule 20 participation, account-order slots, backups, vote verification or the full consensus schedule.

## Reproduction

Use the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1, cached Solidity 0.8.37 and the same sealed archive parent directory as the earlier draw trial. The [build](build.py) checks [dependency fingerprints](sources.json) with CRLF normalized to LF. It compares [compiled code](build.json) before running. Supply a new external work directory with an existing parent.

```sh
python -B -m research.r20_pairs "$ARCHIVES" "$WORK"
```

The [runner](replay.py) writes a deterministic `summary.json`, per-size prices and receipts, and separate control receipts. The [controls](controls.py) check v1 and v2 substitution in both directions, a weight-only change, an account move, changed keys and a 257-position list with an odd final page. [Contract tests](PairWeights.t.sol) also check provider schema, stale prior roots, failed fresh opening and subsequent-day reuse. Refusal controls are excluded from successful cost totals.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
