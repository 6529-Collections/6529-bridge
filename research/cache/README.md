# Reusing two authenticated roster lists

This experiment compares [WindowLink](../window/README.md) with a verifier that reuses two roster lists. Across 17 signed handovers the number of storage slots going from zero to nonzero fell from 972 to 112. The comparison keeps each day's public authorization and every participation check.

## Replay the comparison

Use the [repository Python environment](../../requirements-ci.lock), Foundry 1.7.1 and a cached Solidity 0.8.37. From the checkout root, choose a fresh directory outside the repository.

```sh
python -B -m research.cache ../roster-run
```

The command uses [the WindowLink harness](../window/__main__.py) to check the original files and derive V2. [The cache generator](derive.py) produces four more files in the new project. The command checks [the pinned hashes](pins.json), builds for Prague on local chain 31337 and runs 59 tests. Pass `--build-only` to omit the tests. Existing directories are refused. No source files in the checkout are rewritten.

Each run checks creation bytecode and runtime templates for 22 original artifacts, four V2 artifacts and five cache artifacts. The two comparison contracts use the original constructor and evidence formats. Both are new local deployments. Their storage layouts differ, so these results do not support replacing code over an existing verifier's storage.

## Why two lists suffice

Let E be the selected epoch and T the endorsed epoch E+2. Both must lie on the same UTC day D. The verifier checks the signed frames in T and the first available frame of T+1. Its two four-epoch participation windows together use T−7 through T−3.

* Early on D, old observations can still refer to D−1. The verifier retains both lists and matches participants by key ID.
* The verifier installs D+1 within that link only when the terminal frame crosses midnight. T is then the last epoch of D. Even T−7 falls on D because the two supported days contain 36 or 360 epochs. All remaining voters use D. Proposers in the terminal frame use D+1.
* At that point E is the last epoch meeting the same-day rule for E and E+2 on D. A later accepted E must belong to a later day. Overwriting D−1 with D+1 therefore discards no list needed by a subsequent link.

A caller cannot skip a missing authorization by providing a fresh list. On a new day the verifier authenticates the full list against the stored root, including its day, sorted key IDs, accounts, weights, flags and key preimages. It validates every affine point and stores the 128 returned bytes as four words at that index. Shrinking the list removes the unused rows and clears their points. Reads require the exact day and root. A matching index in a reused list gives no access to an old key.

This argument requires strictly increasing accepted epochs. Staged recovery can revisit older observations and uses its original verifier. The same restriction applies to any future path that can move backward. The cache bounds the storage for lists only. Public day authorizations remain in storage.

## Evidence and limits

The [compressed evidence](histories.xz) stores two signed packages and four early-epoch suffixes. After XZ decompression the ABI types are `bytes, bytes, bytes[4]`. [The decoder](__main__.py) reconstructs each shared prefix once and checks the SHA-256 of every resulting fixture before compilation.

[The compact builder](../../tools/r19/compact.py) produced both packages from closed synthetic proofnic and prooflive exports. Each starts at genesis and selects 17 epochs from 33 to 609 in steps of 36. For each of days 1 through 4 after genesis, an extra proofnic sequence extends the required handovers by the first eight selected epochs of that day. The fixture stores only those extra links. The original six-to-five removals reuse the WindowLink fixtures.

[Signed comparisons](CacheLink.t.sol.in) check published checkpoints, events and all authorized days. They include repeated evidence, a skipped handover, bad key and flag data, a late failure followed by retry, a pause and a single batch containing all 17 links. The batch exercises semantics under the test runner's gas budget. [Separate list tests](CacheRows.t.sol.in) check replacement by unrelated keys, removal in the middle, changes of index, weights and flags, and regrowth. Synthetic combinations of lists do not establish a common finalized history.

Signed tests use 300-second slots. The 30-second profile has a pinned constructor test here. V2 also tests the draw and retention logic with both calendars. No public deployment, live transaction or asset authorization is involved.

## Prague measurements

These proofnic measurements count changed persistent slots and transitions from zero to nonzero at the verifier. Summed across the 17 updates, V2 changed 1,102 slots and the cache changed 306, counting each slot once per update. The first update fills both lists. The third starts the rolling participation window. Subsequent updates in this history create one new authorization slot each. Growing a roster or changing zero values can require additional slots.

| End height | V2 new slots | Cache new slots | V2 gross call gas | Cache gross call gas |
| --- | ---: | ---: | ---: | ---: |
| 264 | 107 | 95 | 7,997,445 | 7,748,552 |
| 551 | 54 | 1 | 6,773,350 | 5,712,040 |
| 839 | 55 | 2 | 6,933,295 | 5,877,706 |
| 4871 | 54 | 1 | 6,916,746 | 5,859,609 |

Each gas figure measures the call to `advance` after prior updates in a separate setup transaction. The figures exclude transaction intrinsic charges and deployment costs. Host hardware affects elapsed time. This test does not measure validator throughput or bound future gas costs.

## Amsterdam simulation

A separate simulation ran the same proofnic history through the Amsterdam fork of the Ethereum execution layer specifications at commit `16898000911c1e3caa57be08509536c10ae92d3e`. It used local chain 31337, a synthetic block limit of 199,999,619 gas and a 90,000,000 gas allowance per transaction. The simulation used the fork's transaction processor with an explicit sender for unsigned local transactions with zero fees. It checked the resulting checkpoints, authorization values and cached rosters against the source records, including 7,140 storage words across 34 roster snapshots.

These gas charges include transaction data and persistent state costs. Each new slot cost 97,920 state gas in this simulation. The Forge command above runs the verifier tests without this separate simulator.

| Verifier | New slots | Execution gas | State gas | Gas for 17 updates |
| --- | ---: | ---: | ---: | ---: |
| CompactLink | 1,496 | 125,163,509 | 146,488,320 | 271,651,829 |
| WindowLink (V2) | 972 | 118,263,322 | 95,178,240 | 213,441,562 |
| CacheLink | 112 | 110,099,642 | 10,967,040 | 121,066,682 |

The cache reduced gas for the 17 accepted updates by 92,374,880, or 43.28% relative to V2. This excludes deployment and refused duplicates. Retrying each accepted update once cost another 42,681,624 gas for each verifier with no storage changes.

| End height | V2 simulated gas | Cache simulated gas |
| --- | ---: | ---: |
| 264 | 17,897,385 | 16,592,052 |
| 551 | 12,013,282 | 6,315,612 |
| 839 | 12,317,000 | 6,625,051 |
| 4871 | 12,231,990 | 6,538,493 |

The first call paid 9,302,400 state gas for 95 new slots and 7,289,652 execution gas. Verifier creation cost 63,597,575 gas for V2 and 64,383,475 for the cache. Both required a separate helper costing 14,660,783 gas.

The first update installs two lists. It failed with allowances of 16,000,000 and 16,777,216. In the second case a nested pairing call ran out of gas. The update succeeded with allowances of 17,000,000 and 18,000,000. The next two updates both succeeded at 16,000,000. A different start at height 1847 required one list for the update to 1895. That update succeeded at 16,000,000 with a charge of 11,419,894 gas. With the current list already available, the next update to 1927 cost 6,034,391 for the cache and 6,028,150 for V2. These probes give bounds for the tested inputs. The final charge alone does not establish the minimum allowance.

The 17 separate calls carried 662,916 input bytes in total. A single `advance(bytes)` containing all links takes 660,804 bytes including the selector and ABI wrapper. For this zero-value call with an empty access list, the Amsterdam data floor is 15,000 plus 64 gas per input byte. The resulting 42,306,456 exceeds the separate 16,777,216 limit. The successful Forge batch therefore gives no evidence that Amsterdam can accept that transaction.

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
