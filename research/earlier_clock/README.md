# Reading earlier finalized 6529chain facts

A later native checkpoint can prove a fact at a block the direct relay cannot select. The first run used the sealed 900-slot proofclock archive. It contains 860 blocks and 103 durable records from epoch 2 through epoch 108. The original [EarlierFacts](../../test/r19/state/EarlierFacts.sol) reader proved all 100 records whose first finality observation was at or before the accepted epoch 107 block.

## What the reader proves

1. [DelayedClock](../../test/r19/compact/DelayedClock.sol) accepts a newer checkpoint under the pinned synthetic genesis and the existing native endorsement checks. The reader checks that verifier and its bootstrap.
2. The caller supplies a block that observed finality for the requested earlier checkpoint. A native history proof links the observer to the accepted block. The two-byte identity proof `0100` applies only when they are the same block.
3. The reader opens the observer's `0x0c1a` Finality record. The finalized root must match the requested block. A justified root alone fails.
4. A second state proof opens the caller's exact key at the earlier block. The returned epoch comes from the observer. Height, rule and native time come from the earlier block. The test compares the entire ABI return with the native bytes.

Each call uses one selected key. The three keys were Finality, `0x0001` for the current TDH cycle and `0x0d030000510a` for TDH day 20746. The two application keys have proven absence through block 239. Both first appear at block 240, epoch 30. The 280-byte day body matched the sealed native day file. At the 100 eligible checkpoints each application key was present 72 times and absent 28 times. This establishes a day record, with no claim about a specific wallet.

## Checkpoints around missed slots

An epoch has eight 30-second slots. A missing start can leave a finalized checkpoint at the previous block. A late observation is a separate case. Epoch 88 had an exact start and its observer arrived one slot after the epoch 92 boundary.

| Finalized epoch | Boundary slot | Actual block slot | First observer slot | First usable later epoch | Minutes from block to supporting evidence |
| --- | --- | --- | --- | --- | --- |
| 88 | 704 | 704 | 737 | 96 | 56 |
| 92 | 736 | 735 | 760 | 96 | 40.5 |
| 93 | 744 | 744 | 777 | 98 | 44 |
| 94 | 752 | 751 | 784 | 98 | 40.5 |
| 95 | 760 | 760 | 795 | 100 | 44 |
| 97 | 776 | 775 | 808 | 101 | 40.5 |
| 99 | 792 | 791 | 824 | 103 | 36.5 |

Epochs 89, 91, 104 and 106 have no separate durable record. The epoch 89 block was at height 708, slot 712. Heights 722 through 729 carried its justified root while the finalized epoch remained 87. Finality advanced to 88 and then 90. Presenting the real epoch 89 path and the height 722 observation reverted with `WrongCheckpoint()`.

The original 214 Finality paths covered all observers. They lacked selected blocks for epochs 2, 3, 92, 94, 97 and 99. A fresh stock Validator replay produced those six paths. Of the 101 durable checkpoints through epoch 105, the original Finality paths covered 94 at epoch 107 and the expanded set covered 100. The epoch 105 record first appears at height 832. The accepted epoch 107 state is at height 825, even though its supporting evidence reached height 850. Using that later observer against height 825 reverted with `WrongObserver()`. Epochs 107 and 108 also need a later accepted state.

## Local costs and time

One run advanced directly from genesis to epoch 107. A second advanced through all 95 supported checkpoints in order and read every earlier fact as soon as its observer was covered. All 300 overlapping ABI returns agreed. The direct run used identity once, for epoch 103. The sequential run used it 91 times. The other reads needed history paths.

| Operation | Fixed epoch 107 median gas | First usable endpoint median gas | Fixed epoch 107 median input bytes |
| --- | --- | --- | --- |
| Native advance | 6,470,380 | 5,827,764 | 33,604 |
| Earlier Finality | 129,273 | 109,656 | 3,396 |
| Earlier TDH cycle | 127,809 | 108,209 | 3,236 |
| Earlier TDH day | 128,323 | 108,712 | 3,492 |

| Cost for the same 100 day lookups | Fixed epoch 107 | First usable endpoint |
| --- | --- | --- |
| Advances | 6,470,380 | 581,299,313 |
| 100 day reads | 12,590,511 | 10,814,278 |
| Total gas | 19,060,891 | 592,113,591 |

The first schedule waits until epoch 107 for every answer. The second delivers answers throughout the run. Neither total includes deployment or failed controls.

Deployment cost 2,218,551 gas for the helper, 9,269,745 for DelayedClock and 1,565,486 for EarlierFacts. Each read is a standalone local transaction including intrinsic gas. A view call can also run without submitting a transaction. No batching or transaction pricing is assumed.

For the first usable later endpoint, the median time from the source block to its first native finality observation was eight minutes. The median additional wait to supporting evidence was 12 minutes. Total age ranged from 20 to 60 minutes. These are native timestamps for the historical path. They exclude proving time, destination inclusion and destination finality. A direct read at the original checkpoint can be earlier.

## Completing the 103 original records

A second sealed prefix covers 2,928 slots and 2,563 blocks. Every original block row, durable record and state path matched. The first eligible later endpoint for the epoch 105 record was epoch 108. The epoch 107 and 108 records first became readable under epoch 112. The respective ages at supporting evidence were 32.5, 40 and 36 minutes. The underlying source timestamps remain unchanged as the verifier advances.

All four runs below returned identical results for the 309 queries. Each TDH key was present at 75 earlier checkpoints and absent at 28. The first available run made 97 advances. Each fixed run made one advance from genesis.

| Delivery schedule | Advance gas | Gas for 103 TDH day calls | Median TDH day call gas |
| --- | --- | --- | --- |
| First available through epoch 112 | 598,748,549 | 11,177,306 | 108,724 |
| Fixed epoch 112 | 9,691,329 | 12,999,957 | 128,310 |
| Fixed epoch 267 | 9,920,109 | 13,179,363 | 129,892 |
| Fixed epoch 331 | 10,800,424 | 13,375,848 | 131,800 |

## Extending historical reads through epoch 331

A second native export covered all 2,563 blocks. Within epochs 2 through 331 the Validator had 275 durable checkpoints. There were 226 with a direct delayed proof. Among the remaining 49, 28 selected an earlier block at a missed boundary. Another 21 had a late first observation. The original delayed openings lacked 30 selected paths and covered every observer. The new export filled all 30 gaps.

The epoch 331 checkpoint selected height 2,320 at slot 2,648. Its first observer was height 2,341 at slot 2,672. Epoch 335 at height 2,349 covered that observation. Its last supporting block was at slot 2,720. This historical read therefore waited 36 native minutes.

With epoch 335 as the fixed endpoint, all 275 records passed. Each earlier state returned the exact Finality value. The two TDH keys were present in 247 states and absent in 28. The single advance cost 10,382,098 gas. The 275 day queries cost a further 36,235,706 gas, including 127,960 gas for epoch 331.

Advancing in order through epoch 335 cost 1,723,076,722 gas for 228 updates. The same 275 day reads at their first usable endpoints cost 31,352,993 gas. Their median cost was 110,266 gas compared with 133,304 at fixed epoch 335. In the chronological run 197 observers matched their endpoint exactly. The other 78 used history paths. Native age at support ranged from 20 to 64.5 minutes with a median of 36. Epoch 225 waited longest, until epoch 235. All 825 ABI results agreed between the two runs.

## Reproduce privately

Use the repository Python environment, local Foundry and the pinned Rust toolchain with cached dependencies. Run from the repository root in a noninteractive runner. Replace the placeholders with local inputs and new outputs. Keep logs and evidence on the host.

* `PREFIX` contains the sealed `archive`, `evidence` and `verified.json`. `OPENINGS` contains [the delayed reader's output](../delay_inputs/__main__.py) for the same seal.
* `VALIDATOR` is a local repository containing revision `756669ad3bce2bfc89af45da0f9fca295fac6674`. The export builds a disposable copy in `WORK` and publishes the verified paths to a fresh `EXTRA` directory.
* `ARTIFACTS` and `CACHE` are dedicated local directories. Each JSON output must be new.

```sh
python -B -m unittest research.earlier_clock.test_reader
forge build --offline -j 2 --out ARTIFACTS --cache-path CACHE test/r19/state/EarlierFacts.sol test/r19/compact/DelayedClock.sol
python -B -m research.earlier_clock.export VALIDATOR WORK PREFIX/archive PREFIX/archive/PIN-descendant.json EXTRA
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS SNAPSHOT.json
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS FIRST.json --first
python -B -m research.earlier_clock.verify SNAPSHOT.json FIRST.json
```

The original archive pin SHA-256 is `06cbe4f2d6bff2d9d86e498b742296575128d447e05681ede8b19b37d90861c5`. The DelayedClock bootstrap is `0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014`. The runner checks the stock schedule, history, record files, replayed votes, state proofs, emitted advance events, input bytes, local receipts and final bridge state. It compares results with the [stable report digests](reference.json) after removing local block hashes, transaction IDs and stopwatch readings.

For the longer history use `LATER`, its delayed openings `LATE_PATHS` and the independently supplied SHA-256 of its archive pin. The measured `LATE_PIN` is `7700ea7be0a52f3de6780c51b8f3c1d4d5d181bd63d15d6eae13d479d8f166f5`. The extension checks the 860-block original prefix before using a later endpoint. The additional export is needed only for a larger group of earlier facts.

```sh
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS EARLIEST.json --first --later LATER LATE_PATHS LATE_PIN
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS AT112.json --end 112 --later LATER LATE_PATHS LATE_PIN
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS AT267.json --end 267 --later LATER LATE_PATHS LATE_PIN
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS AT331.json --end 331 --later LATER LATE_PATHS LATE_PIN
python -B -m research.earlier_clock.export VALIDATOR WORK LATER/archive LATER/archive/PIN-descendant.json LATE_EXTRA
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS WIDE.json --end 335 --later LATER LATE_PATHS LATE_PIN --cohort 331 LATE_EXTRA
python -B -m research.earlier_clock PREFIX OPENINGS EXTRA ARTIFACTS WIDE_FIRST.json --first --later LATER LATE_PATHS LATE_PIN --cohort 331 LATE_EXTRA
python -B -m research.earlier_clock.verify SNAPSHOT.json FIRST.json EARLIEST.json AT112.json AT267.json AT331.json WIDE.json WIDE_FIRST.json
```

## Limits

The measured claims use synthetic Rule 1 history, a pinned local verifier and a disposable Prague Anvil on chain 31337. No signing group, production authority, external provider, wallet access or asset movement is involved. The stock clock and delayed verifier retain their existing limits. Historical reads depend on retaining the observer and state witnesses. A failed path gives no result. Authentic absence returns an empty record.

The control calls check the exact error selector for an unfinalized checkpoint, incorrect roots, fields, keys, wrong-block paths, missing evidence, an inapplicable identity proof and a later observer. Consumer tests check exact epoch and freshness at the inclusive age boundary, one millisecond past it and before the source time. The age check is an illustrative local policy. EarlierFacts imposes no application freshness rule.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
