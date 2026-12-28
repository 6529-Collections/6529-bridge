# Append three sealed updates to a one-year local cache

This experiment covers only the synthetic Y history with 30-second slots, no gaps and native rules 1 through 18. The [reference producer](../stock_refresh/producer.py) supplies the seal, route and expected output hashes. The reader can start at slot 1051200 and advance in order through 1051224, 1051248 and 1051272. A restart repeats the initial scan. It never loads a saved cache or accepts a caller's roster as authority.

## Run locally

Use the project Python environment from the repository root. On Windows use the verified hidden launcher and capture both streams. Set `PUBLIC` to the sealed synthetic Y public directory, `OUTPUT` to a fresh external directory and `REFERENCES` to the four independently recorded source reports. Keep more than 19.75 GiB free on the output volume.

```text
python -B -m research.stock_tail.test_tail PUBLIC
python -B -m research.stock_tail PUBLIC OUTPUT
python -B -m research.stock_tail.compare OUTPUT REFERENCES
```

Each slot directory has an `offer.json` file with the selection, origin, digest checks and times. Midnight has no eligible publication. Each later directory also has `advance.bin`, the exact ABI link bytes without a function selector. The last command runs separately after all three updates. It compares the selections, both ancestry paths, nine signed frames per link and the full ABI against the pinned reports. The parser and producer never read these reports.

## What is retained

The [initial scan](../stock_windows/reader.py) checks the pinned calendar, rosters, packed signed history, transaction history tree, record log and sparse row manifest. The reader builds eight resumable SHA-256 states from the actual bounded prefixes. It includes the native proof inventory in exporter order. It retains block, row and opening digests and caches the verified rows needed by the 365 handovers.

Each update rechecks the old and new seals and source domain. It copies the digest states and reads the additional 24 blocks, their offsets, slots and leaves. It verifies parent links, context and leaf hashes, then extends only newly complete pairs in the history tree. It binds the three new finalized records to the actual signed headers and checks the new row and proof inventory against the new seal. Each new state row must match the schedule, signed block, included votes and history root. Reads beyond the current cut fail.

Existing bytes are assumed immutable. The reader checks the retained hash states and verifies uncached data on use. It does not rescan every old file for in-place edits. The cache stays inside one process. A failed append leaves the previous view available.

## Publication boundary

The reader recomputes the 365-step route and checks its digest before choosing the greatest eligible epoch. At each update the most recent native finalization lacks support within the cut. The preceding epoch has nine signed frames and four units of endorsement weight. The two ancestry paths start at the accepted genesis and at roster origin height 1050960, epoch 131370. The prepared authority does not replace the accepted checkpoint.

This is a source comparison. It does not verify native signatures, prove remote finality, submit a transaction or change the operator's freshness, spending or sponsorship policy. Timing covers reading, selection, encoding and local writes. It excludes EVM execution, transport and the wait for source blocks.

## Local measurements

The measured process peaked at 745.44 MiB of resident memory. The `elapsed.json` values include writing each offer. The timer inside each offer ends after writing the ABI and before writing that JSON.

| Sealed slot | Selected epoch | ABI bytes | Elapsed seconds |
| ---: | ---: | ---: | ---: |
| 1051200 | None | 0 | 77.032 |
| 1051224 | 131400 | 42624 | 1.355 |
| 1051248 | 131403 | 42720 | 1.376 |
| 1051272 | 131406 | 42688 | 1.348 |

The update timings assume this cache is already warm and the new sealed data is locally available. They do not predict other hosts or larger rosters.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
