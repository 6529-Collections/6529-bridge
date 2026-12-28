# Local Rule 1 roster draw measurements

**At 13,796 active unit keys the recurring draw dominates a dense schedule.** The original standalone roster costs 132,503,877 gas to deploy and populate. A full epoch then costs up to 9,524,184 gas. In a seven-day projection with 360 fresh draws daily, fixed cost accounts for 3.72% of the total. The measured size-aware variant cuts projected gas by 37.75% with the same ordered committee and index hashes.

This experiment uses closed synthetic native exports, local Prague chains and generated contracts in new scratch directories. It leaves the original sources, consumer and deployed bytecode untouched. An implementation change would require new code pins and integration validation. None of the alternatives has been adopted by the verifier.

## Evidence and boundary

The SHA-256 digest covers the signed blocks in order, each prefixed with its big-endian uint64 length. Each history contains heights 1 through 72. The index is the omitted voter on duty 65, included at height 66.

| Keys | Omitted index | Signed history digest |
| ---: | ---: | --- |
| 1,000 | 727 | `ed526a57a0ecdde018f2c09e00c7c01b7af35450206b0fb82bd784d57b983419` |
| 11,781 | 4,789 | `c3af3efe16cf3860d56d22677e531ee84b8261e88fcde8201ae53d2236457667` |
| 13,796 | 9,975 | `3a9f0dfc71c32a64bbcb1319bb1d4d2be5c7967e68c3b8ec7640295357ac3482` |

The comparison uses the ordinary unit-roster loader and a fresh local chain per implementation and size. The loader recomputes the roster tree and key IDs, checks the genesis commitment and exported roster, verifies the seed mix chain and compares proposer choices, native committee membership, and positive-count voters to the native rows. Every variant checks its page endpoints, proposer lookups, packed duty indices and ordered ID slices against the Python implementation for all ten observed epoch seeds. Only slots 1 through 72 have native comparison rows. Later slots of epoch 9 use the Python reference. No new signature verification or finality decision occurs here.

All variants retain the pinned root check, exact 73-byte row decoding, unit weights, flags, strict ID ordering, cumulative page checks and immutable page size and code hash checks. The consuming verifier must still supply the authorized roster, network and seed mix. A sender cannot supply a permutation, index, slice hash or trusted alternate draw. Reusing an existing prepared result requires the same epoch and seed in the same pinned contract.

## Deployment and recurring costs

Gas numbers below are local receipt measurements. Fixed gas includes a standalone deployment and all 512-key append transactions. The cold epoch column is the largest first preparation for a full epoch among epochs 1 through 9. All submissions fit 16 million gas. Slot 0 has no duty, which makes epoch 0 slightly cheaper.

| Keys | Original fixed | Original cold epoch | Sized fixed | Sized cold epoch |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 10,721,657 | 862,061 | 11,196,891 | 534,980 |
| 11,781 | 113,420,256 | 8,031,356 | 117,941,031 | 4,913,923 |
| 13,796 | 132,503,877 | 9,524,184 | 137,780,769 | 5,774,706 |

At 13,796 keys the original installation splits into 1,159,898 deployment gas and 131,343,979 gas across 27 appends. The largest append used 4,922,980 gas. The sized installation splits into 1,259,943 and 136,520,826, with a 5,115,106 peak append. Dense full-day totals are 3,561,210,117 and 2,216,674,929 gas respectively. Each such day entails 388 transactions assuming a fresh deployment, no duplicate preparations and one transaction per epoch.

| Change at 13,796 keys | Fixed gas | Cold epoch | Projected dense week |
| --- | ---: | ---: | ---: |
| Original | 132,503,877 | 9,524,184 | 24,928,234,325 |
| Cache result hashes in one code page | 132,545,032 | 8,314,716 | 21,880,885,155 |
| Also expand ID and index pairs during each draw | 132,589,066 | 8,413,097 | 22,129,113,513 |
| Store the pairs on daily pages instead | 137,713,647 | 6,884,416 | 18,312,709,460 |
| Also consume four draws per loop | 137,765,773 | 5,774,073 | 15,515,009,982 |
| Also size the result page from the roster | 137,780,769 | 5,774,706 | 15,516,710,078 |

1. The cache variant stores the eight duties' hashes behind a single checked STOP-prefixed immutable code page per seed. Each pointer replaces many separate persistent words. It helps large lists, but always reserving 80 words increased the 1,000-key cold draw from 862,061 to 1,056,301 gas.
2. The paired variant uses a 34-byte index and ID together in memory. Rebuilding every pair on every draw loses ground against the cache-only variant. The stored variant instead writes the internally derived two-byte position once per key during the daily scan. The shuffle swaps exactly 34 bytes per position and extracts both outputs from the final order.
3. The unrolled variant consumes the same four high-to-low uint64 values per native hash, in order, preserving every swap. A short tail performs the exact remaining swaps.
4. The sized variant reserves one index word plus `ceil(N/1600)` key-slice words per duty. This follows from eight slots and at most 200 identifiers per slice. It retains the large-list savings and avoids the small-list regression.

The read probe measures gas around calls from a separate local consumer, including the loop and digest fold, excluding transaction overhead. Each probe starts cold. At 13,796 keys a single slice costs 8,941 gas original versus 9,608 sized. One index hash costs 8,550 versus 9,236. Reading all nine slices of duty 71 in a shared call costs 43,704 versus 29,707. Separate transactions cannot count on warm access. The projections exclude these reads.

## Schedule sensitivity

One native epoch spans eight 30-second slots. The dense projection charges seven independent daily installs, one measured epoch 0 and 2,519 full epochs at the measured peak. Only the first epoch of the whole schedule gets the slot-zero discount. A sparse projection charges seven installs and the specified number of distinct full epochs each day. These projections represent **Rule 1 workload equivalents**. The signed data covers a short first-day history. New-day authorization, changes in size, weight, flags, proposer rules or key set require separate validation. The current pilot accepts only day 20746. No permanent reuse across distinct daily roots is assumed.

| Distinct epochs each day, 13,796 keys | Original week | Result-page-only week | Sized week |
| ---: | ---: | ---: | ---: |
| 1 | 994,196,427 | 986,018,236 | 1,004,888,325 |
| 2 | 1,060,865,715 | 1,044,221,248 | 1,045,311,267 |
| 12 | 1,727,558,595 | 1,626,251,368 | 1,449,540,687 |
| 24 | 2,527,590,051 | 2,324,687,512 | 1,934,615,991 |
| 360 | 24,928,234,325 | 21,880,885,155 | 15,516,710,078 |

For a sparse pilot, check `prepared(epoch, seedMix)` first and reuse a cache across links using the exact same authorized seed. At full scale the sized variant beats original after two distinct full epochs and the cache-only alternative after three. When all days are dense, projected weekly totals for the sized variant are 1,426,526,190 at 1,000 keys, 13,208,660,647 at 11,781 keys, and 15,516,710,078 at 13,796 keys.

The totals cover only the roster and draw component. They exclude vote verification, other contracts, deployment by a parent factory, transactions consuming the draws, finality, storage pricing changes and fees. The additional immutable pages and larger daily data persist. The experiment has no eviction mechanism. We measured the contracts with fixed seeds. The test leaves open how much storage public preparation would use.

## Reproduction

Use the repository's Python environment and pinned Foundry tools. Run each experiment from the repository root with the noninteractive launcher and a new output directory outside the checkout. The offline build uses two jobs, Solidity 0.8.37, Prague, the IR pipeline, 200 optimizer runs and no bytecode metadata hash.

```sh
python -B -m research.scale_draw ROWS_13796 ROWS_11781 ROWS_1000 --out NEW
python -B -m research.scale_draw.edges NEW/sized/out
```

Each rows directory needs the same native `profile.json`, `rosters.json` and numbered block rows 1 through 72 as the standalone UnitRoster check. The CLI defaults to all six cases. Use `--variants original sized` to select those two. It writes generated sources, build logs, receipts and result JSON. The program checks the baseline source digest before generating fresh experimental files. Baseline creation bytecode matched the standalone artifact, and every baseline receipt matched its standalone calldata digest, size and gas at all three scales.

The edge check covers counts 1 through 5, 511, 512, 513, 1,600 and 1,601. It exercises the shuffle remainder, page boundaries, epoch 0 and 359, invalid row account bytes, incomplete installation, missing seeds, non-duty slot zero, excessive offset and epoch 360 rejection.

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
