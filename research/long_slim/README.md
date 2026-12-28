# Reopening rosters during recovery

After a 30-day outage, both verifiers published the same native checkpoint at height 8,640. The [marker](../long_link/README.md) stored the complete daily lists and each participant's history. The version here checks the lists again in memory on every call. Across the 30 preparations and one publication this reduced new storage words from 2,976 to 723. The calls carried 86,400 more bytes.

## Reproduce the comparison

Use Python 3.12 with the [repository dependencies](../../requirements-ci.lock), Foundry 1.7.1, Anvil and a cached Solidity 0.8.37. The fast tests require no history files.

```sh
python -B -m unittest research.long_slim.test_recovery
```

For the full comparison use the same independent synthetic export as [the original month experiment](../long_link/README.md). Set `START` to the directory with the anchor and start ABI, `MONTH` to the closed month archive and `WORK` to a new directory outside both the checkout and the inputs. Run from the checkout root.

```sh
python -B -m research.long_slim "$WORK" --start "$START" --month "$MONTH"
```

The [archive reader](../long_link/archive.py) verifies the bootstrap, the history of 8,952 signed blocks, the transaction history leaves, the roster file and the observed finality records. The [build](build.py) uses the original marker generator, checks both sets of [source and bytecode hashes](build.json) and changes only the second scratch copy. The [collector](run.py) launches fresh, unforked Prague chains on loopback with chain ID 31337. It uses only local test accounts. Neither input archive is modified.

The CLI checks [the expected measurements](monthly.json) and records the daily transactions and receipts under `WORK`. Each update row in the expected measurements contains the native epoch, input bytes, gas charged, number of new storage words and total changed words. The call digest covers the ordered JSON array of input hex strings for the two deployments and the successful updates. The log digest covers the contract addresses, topics and data for all accepted updates. Both use SHA-256 of UTF-8 JSON with Python's default separators and sorted object keys.

## What each call proves

The public ABI and scope remain the same. The slim reader always supplies the old list in `Link.current`. If the signed suffix crosses midnight it also supplies the successor in `Link.successor`. The contract rechecks sorted key IDs, the compressed key preimages and affine points, activity flags, accounts, weights and the day-bound sum-tree root. The current list must match authority from the published checkpoint or the exact prepared predecessor in the current scope. The successor must match the next root authenticated under that old list.

The `installed(day)` getter reports a previously verified root. A caller must still present the full list. The contract retains the ordered key IDs to interpret prior participation, plus the original commitment to each observed bitmap's length and bits. Each overlapping observation must match, even after publication of a shorter path. The four epochs for each proposer draw come from the same five authenticated records. When the interval crosses midnight the verifier matches old votes by key ID and uses current weights and account order. It preserves the original retention floor and backup rules.

This design keeps every prepared step and historical observation within the finite calendar. It never evicts a list needed to interpret an earlier vote. Storage still grows with the number of prepared days, distinct observations and roster sizes. Anyone with the archive can resume. Without the list preimages a root alone cannot advance the verifier.

## Local Prague receipts

| Measurement | Marker | Slim |
| --- | ---: | ---: |
| Deployment gas including helper | 11,635,446 | 11,557,062 |
| Successful update gas | 258,732,462 | 208,814,129 |
| Largest update gas | 8,645,124 | 6,783,387 |
| Input bytes for updates | 1,208,988 | 1,295,388 |
| New storage words | 2,976 | 723 |
| Changed storage words | 2,984 | 731 |
| One losing duplicate per update, gas | 37,304,280 | 39,272,730 |

The first slim call wrote 27 new words and the second wrote 19. Each of the next 28 wrote 24, including five participation records after rule 3 took effect. The publication added five. The counts come from the verifier's per-transaction storage differences. Successful gas totals include intrinsic and calldata charges. Deployments and failed calls are separate. All 31 successful updates fit the 16,000,000 gas allowance on the local Prague chain.

## Year and leap-year replay

The annual command uses the same executable verifier and bootstrap as the month. Set `YEAR` to the independent year archive with 105,432 signed blocks, 13,176 observed finality records and 367 roster lists. Choose a different fresh output directory. Each horizon starts from genesis on a separate local chain.

```sh
python -B -m research.long_slim "$WORK" --start "$START" --year "$YEAR"
```

For each verifier the two routes used byte-identical inputs for their first 365 preparations. On the shorter route each then published height 105,120. On the longer route each prepared one additional handover and published height 105,408. In both cases the earlier preparations left the visible checkpoint at genesis. The event logs, return bytes, historical participation and published roots matched at every step between the two verifiers.

| Days | Verifier | Successful calls | Input bytes | New words | Prague gas | Last call gas |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 365 | Marker | 366 | 14,377,528 | 36,141 | 3,083,854,782 | 6,619,150 |
| 365 | Slim | 366 | 15,428,728 | 8,763 | 2,477,386,770 | 6,258,477 |
| 366 | Marker | 367 | 14,416,796 | 36,240 | 3,092,292,977 | 6,622,390 |
| 366 | Slim | 367 | 15,470,876 | 8,787 | 2,484,162,575 | 6,260,942 |

All successful updates fit a 16,000,000 gas allowance. The largest slim update used 6,793,227 gas. The 366-day route saved 608,130,402 gas, or 19.67%, and added 1,054,080 input bytes. The table excludes deployment and failed transactions. Repeating each successful update once added 448,871,780 gas for the marker and 472,886,120 for the slim version on that route.

[The annual measurements](annual.json) pin the archive, calls, log sequences and results. Each update sample has the same five fields as in the month record. The update digest covers all rows in compact JSON without spaces. The controls digest covers a separate ordered file of senders, addresses, calldata hashes, charged gas, event logs, returned bytes, heights and storage counts. The full calls and controls stay in the output directory.

These annual results use local Prague receipts. All 367 day-bound roots differ, but the six keys and weights stay the same. The charged gas and calldata illustrate a specific history. They do not establish a bound for larger or changing rosters.

## Amsterdam simulation for 30 days

A separate run used the Amsterdam fork of the Ethereum execution layer specifications at commit `16898000911c1e3caa57be08509536c10ae92d3e`. It supplied an explicit sender to the transaction processor for each unsigned, zero-fee local call. The [simulation results](amsterdam.json) identify the fork, runtime and ordered input digest. The Prague command reproduces those inputs but does not run the Amsterdam simulator.

| Gas charged | Marker | Slim |
| --- | ---: | ---: |
| Deployment including helper | 80,536,262 | 79,977,682 |
| Thirty preparations | 512,706,162 | 266,479,605 |
| Final publication | 8,717,320 | 6,772,384 |
| Accepted updates only | 521,423,482 | 273,251,989 |
| One losing duplicate per update | 77,840,232 | 83,369,832 |

The 31 accepted calls saved 248,171,493 gas, or 47.59%. Of that saving, 220,613,760 came from avoiding 2,253 new storage words at 97,920 gas each. The remaining 27,557,733 came from execution. Both paths received 590,000 gas in refunds. Larger inputs raised the calldata floor on duplicate submissions.

All 31 slim updates succeeded with a 16,000,000 gas allowance. The first three preparations used 8,978,684, 8,128,528 and 8,895,833 gas. The first and third failed with a 9,000,000 allowance and passed at 10,000,000. These results describe the tested calls only. A final charge below an allowance does not guarantee enough gas for nested calls. The simulations provide no public receipt or prediction of fees or elapsed time on another machine.

## Interrupted recovery

Two callers alternate. The other caller previews each update, and a new reader reconstructs the same evidence partway through. A bad terminal opening in the fifteenth preparation reverts with no logs or storage changes. Another caller then succeeds. The controls also reject an omitted current list, an omitted successor at midnight, an extra successor within a day, altered weights, flags, key preimages and malformed points.

In a separate run the callers prepare 30 days and publish only day 7. The old scope and a day-30 proof relabeled with the new scope both fail. Epochs 252 through 259 exercise the midnight and intraday proposer windows with nonempty prior participation. The callers then prepare the remaining 23 handovers under the new scope, publish day 30, and prove one new handover and publication through day 31 at height 8,928. The two verifiers agree on the events, return bytes, heights, participation masks and final roots.

The fixture uses six unchanged keys and weights, distinct daily roots, 300-second slots and eight-slot epochs. The finite calendar retains rule 18 after the last activation. The experiment relies on the pinned genesis, correct native key registration, native finality safety and at least one honest validating participant in each counted endorsement. It verifies the selected openings and signed suffixes without executing the entire intervening history in the EVM. It establishes no authority over real assets. The tests leave changes of membership and production roster sizes unmeasured.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
