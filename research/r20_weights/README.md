# Rule 20 weight tables

This consumer opens an already authenticated 0c29 digest pair. It does not establish finality or the provenance of a table. The [provider interface](IR20Roots.sol) has two reads. Its `bootstrap()` identifies the accepted history. Its `table(day)` returns the ordered key digest, weight digest, count and W, X, F for a finalized, immutable day. The provider must reject requests for unverified records. Applications must independently pin the provider and consumer addresses, code and constructor inputs. This experiment uses no proxy, privileged submitter or root setter.

## Verification

The [consumer](R20Weights.sol) checks the configured provider's code hash and bootstrap. To reuse membership, both adjacent authenticated days must have identical key digests and counts. The digest is Keccak over the concatenated canonical 48-byte compressed public keys in native order.

Anyone can call `open(uint32 day, bytes rows)`. Each row contains a big-endian uint64 weight and one flag byte. The raw bytes have no count prefix. Keccak of those exact bytes must match the weight digest. The contract accepts between 1 and 4,096 entries and requires positive total W as a local transition limit. It allows individual zero weights. It sums all weights into W, active weights into X, and first-day weights into F. The only accepted flags are 0 for inactive, 1 for first and 2 for active. Both flags together are invalid. The contract accepts tables with X equal to zero. Storage confers no quorum.

All checks precede publication. The full table fits in one transaction using one or two code pages, each holding at most 2,048 rows after an initial STOP byte. A failed call leaves no partial result. A second successful opening for that day is impossible. After acceptance, `row(day,index)` returns weight, first and active. The caller must check active when using voting power. The other views are `totals(day)` and `packed(day)`.

The key digest says nothing about accounts or whether power was earned correctly. Other consumers must separately authenticate account bindings and any full roster metadata they need. A changed key, a different key order or a different count requires a new roster path.

## First transition

The [first-day adapter](R20FirstWeights.sol) can read a legacy day's ordered key digest and count from a second pinned verifier with the same bootstrap. For later transitions it uses the ordinary provider.

The [historical adapter](R20LegacyWeights.sol) demonstrates the one-time cost when that digest is absent. It supports only the three earlier synthetic weighted windows and their complete first list for day 20746. Anyone can call `bindLegacy()` once. No caller supplies keys, account data, page addresses or list order. It confirms the authorized old root, reads the old window's book and derives its first page addresses in creation order. It requires the exact 169-byte row layout from the earlier replacement-weight experiment. It reconstructs the canonical compressed keys from previously verified affine coordinates and checks every KeyId before retaining the ordered digest and count.

The layout and page order are part of the pinned old program. Applying this adapter to an unrelated code layout would require separate checks. The cost of verifying and installing that old list has already been paid.

## Measured projections

The 05, 06 and 07 signed predecessors have no 0c29 record. The [fixed projection](Projection.sol) supplies the independent [ordered table vectors](../r20_list/vectors.json) for measurement only. It has no authority in a real handover. The [rehearsal](replay.py) also reconstructs the old signed branch, checks the old and incoming ordinary roots and verifies every new weight against the prior list experiment. It compares all packed bytes, checks lookups across the 2,048-row page boundary and rejects malformed or repeated submissions.

These are local Prague receipts on chain 31337, including calldata and persistent storage. The comparison starts after the same predecessor, with the new digest pair already available. It excludes provider authentication, signature verification and deployments. Simulated refusals use read-only calls.

| Seats | Prior weight pages | With prior key digest | Savings | Legacy key check | Legacy open | Legacy combined | Savings |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 5,538,903 | 2,536,812 | 54.20% | 1,006,856 | 2,540,178 | 3,547,034 | 35.96% |
| 2,000 | 11,025,342 | 4,969,266 | 54.93% | 2,048,336 | 4,972,578 | 7,020,914 | 36.32% |
| 4,096 | 22,453,586 | 10,122,448 | 54.92% | 4,614,053 | 10,125,737 | 14,739,790 | 34.35% |

The legacy comparison spans two transactions. The binding call takes four input bytes. Both opening variants use the same input size. The deployment charges below are separate. The projection column covers only the stand-in provider.

| Seats | Prior input bytes | Open input bytes | Projection gas | Ordinary deployment gas | Legacy deployment gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 10,848 | 9,124 | 232,923 | 745,200 | 1,096,352 |
| 2,000 | 22,208 | 18,116 | 232,957 | 745,188 | 1,096,362 |
| 4,096 | 46,208 | 36,964 | 232,963 | 745,200 | 1,096,384 |

## Reproduce offline

Use the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. The [build](build.py) uses a fresh external directory for each run. The [tests](R20Weights.t.sol) exercise the pin checks, start from a verified old key order, malformed flags and counts, changed membership, wrong tallies, zero-weight entries, a held table and replay refusal. The comparison checks [compiler fingerprints](build.json) before deploying.

For the historical run, use the `checkout` commit in the inventory and its pinned `reweight_prefix` artifacts. The original lab started at `base` with additional local modules. The later commit captures all 33 exact inputs. The [dependency inventory](reference.json) lists the prior modules and data pins by relative path, with SHA-256 normalized from CRLF to LF, and records the expected installed program hashes. The historical reader checks its own original archive and opening digests. The separate [archive list](../r20_list/archives.json) pins the public projection inputs. No signatures, operational keys, active nodes or remote service are needed.

For each row use the previous checkout as `REF`, the corresponding existing `work/foundry-out` as `OUT`, and the sealed predecessor archive and its height-279 companion. Run these commands from the Rule 20 checkout with fresh output paths.

```sh
python -B -m research.r20_weights "$REF" "$OUT05" "$ARCHIVE05" "$COMPANION05" 1000 "$WORK05"
python -B -m research.r20_weights "$REF" "$OUT06" "$ARCHIVE06" "$COMPANION06" 2000 "$WORK06"
python -B -m research.r20_weights "$REF" "$OUT07" "$ARCHIVE07" "$COMPANION07" 4096 "$WORK07"
```

Each run creates a fresh local chain, uses development accounts for zero-value calls, and writes `comparison/summary.json` and `comparison/receipts.json`. The summaries identify incremental charges. The receipts also contain the preceding replay and the earlier weight-only update used as the baseline.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
