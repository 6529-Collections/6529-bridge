# Reusing checked public keys in local vote verification

For one checkpoint, [UnitVote](../../test/r19/scale/UnitVote.sol) cost less gas. The measured costs put the projected break-even point at the **second spaced checkpoint** or **third consecutive checkpoint**. The comparison includes installation and ballots. It excludes the common roster work, block verification, finality, claims and relay operations.

## What this checks

[PageVote](PageVote.sol) accepts only local chain 31337. The scale trials cover native Rule 1 on synthetic day 20746 with active, non-first validators of weight one. Native blocks at slots 64 through 72 each carry one aggregate for the preceding slot. The first member of duty 65 is absent. Every other validator signed in epoch 8. Duty 63 belongs to the previous epoch.

1. A relay supplies up to 200 compressed keys and affine points in roster order per call. The contract checks each key ID against [UnitRoster](../../test/r19/scale/UnitRoster.sol) and calls the existing [CheckpointBls.key](../../test/r19/CheckpointBls.sol). It stores each validated pair of coordinates in 96 bytes of immutable contract code.
2. For each ballot the relay supplies the original signed VoteItem, its affine signature and the full ordered duty indices as big-endian 16-bit integers. The contract checks the indices against the native draw for that slot and seed. It retains zero-count entries in the draw, applies each positive count in the aggregate and counts each participating key once.
3. Only a successful full `CheckpointBls.verify` makes `checked(bytes32,bytes)` readable. The cached result binds the roster instance, network, roster root, seed mix and exact vote bytes. A second relay can complete setup or read the same result. A repeated verification reverts.

A consumer must independently authenticate the helper code, native trust anchor, roster transitions, seed, signed block contents, source, target, timing, first participation and finality. The native chain must check key possession. No cache entry confers voting credit or authority over funds. These are BLS measurements. A native post-quantum migration needs its own measurements.

## Prague receipts

Each row compares the same nine signed ballots on one fresh local chain. All gas figures include transaction input. The cached verifier used nine transactions after installation. The original verifier used one or more preparation transactions plus one full verification per ballot.

| Validators | Original transactions | Original gas | Cached gas | Peak cached ballot gas | Pages | Page installation gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 18 | 32,338,967 | 11,084,678 | 1,232,276 | 5 | 40,565,222 |
| 11,781 | 81 | 351,767,237 | 107,404,850 | 11,937,397 | 59 | 477,401,374 |
| 13,796 | 90 | 411,218,866 | 125,597,530 | 13,959,593 | 69 | 559,049,065 |

Standalone deployment cost 1,663,727 gas for UnitVote and 1,780,777 for PageVote. Page installation is additional. Every transaction fit the local 16 million gas limit. At 13,796 validators, checking all nine ballots still cost 125.6 million gas after setup. The common roster figures below include deployment, all entries and draws for epochs 7 and 8.

| Validators | Original ballot bytes | Cached ballot bytes | Page installation bytes | Common roster gas | Common roster bytes |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 176,328 | 10,692 | 144,500 | 12,445,779 | 79,147 |
| 11,781 | 2,185,188 | 59,268 | 1,702,380 | 129,482,968 | 873,283 |
| 13,796 | 2,588,264 | 68,292 | 1,993,524 | 151,552,245 | 1,021,487 |

## Projected daily gas saved

[The calculation](economics.py) charges one deployment for each option and one point installation for PageVote. Spaced checkpoints each use nine fresh ballots. Consecutive checkpoints share the boundary ballot, so the 360-epoch scenario uses nine initially and eight per subsequent checkpoint. That includes one carried duty. Negative values mean installing the pages costs more. These projections repeat a measured window with stable keys. The experiment did not process a full signed day.

| Checkpoints | Ballots | 1,000 validators | 11,781 validators | 13,796 validators |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 9 | -19,427,983 | -233,156,037 | -273,544,779 |
| 4 | 36 | 44,334,884 | 499,931,124 | 583,319,229 |
| 12 | 108 | 214,369,196 | 2,454,830,220 | 2,868,289,917 |
| 24 | 216 | 469,420,664 | 5,387,178,864 | 6,295,745,949 |
| 96 | 864 | 1,999,729,472 | 22,981,270,728 | 26,860,482,141 |
| 360 | 2,881 | 6,762,857,457 | 77,743,448,656 | 90,869,181,361 |

## Changed weights

[WeightRoll](WeightRoll.sol) opens a separate synthetic day 20747. Every weight changes to `2 + index % 7`. All entries remain active and non-first. The opening proves each ordered run of up to 1,024 rows against the new native Merkle sum root, including account, weight, flags, total and day. To check the full key order, the contract starts with a zero word, computes `keccak256(previous || keyId)` for each entry and compares the result with the earlier cache.

| Validators | New weight | Calls per opening | Metadata gas | With order check | Extra gas | Page gas avoided after order check |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 4,997 | 1 | 4,330,020 | 4,798,478 | 468,458 | 40,096,764 |
| 11,781 | 58,905 | 12 | 50,747,615 | 56,089,460 | 5,341,845 | 472,059,529 |
| 13,796 | 68,977 | 14 | 59,439,532 | 65,700,962 | 6,261,430 | 552,787,635 |

The last column subtracts the extra order check from the page installation cost. It excludes the separate comparison helper, which costs 832,911 gas to deploy. Both scans use equal input lengths. Read-only calls confirmed every returned coordinate byte. Replacing one ID while preserving the totals prevented rebinding.

Coordinates are public. This result concerns eligibility to reuse them under the new root. The caller still has to authenticate that root through consensus. Fresh weighted duties, votes and finality would require a weighted verifier. Neither participation nor voting power carries over.

## Reproduce

Use the repository root, bridge Python dependencies, Foundry 1.7.1 and Solidity 0.8.37. Run these offline checks in CI. Scope `FOUNDRY_TEST` to the test command so Foundry discovers the research suite. Expect four Solidity tests and ten Python tests.

```sh
python -B -m unittest -v research.scale_points.test_points
FOUNDRY_TEST=research/scale_points forge test --offline -j 2 --match-path research/scale_points/PageVote.t.sol --out work/points-test --cache-path work/points-test-cache
```

The optional [runner](benchmark.py) uses a fresh local Anvil instance and zero-value transactions. It accepts no external endpoint or credentials. With no rows directory it uses [the six-key fixture](../../fixtures/r19/native-votes.abi) and its seven nonempty one-signer duties. That fixture tests interoperability separately from the scale measurements.

```sh
forge build --offline -j 2 research/scale_points/PageVote.sol research/scale_points/WeightRoll.sol test/r19/scale/UnitRoster.sol test/r19/scale/UnitVote.sol --out work/points --cache-path work/points-cache
python -B -m research.scale_points.benchmark work/points --check
```

To reproduce a scale run, supply a closed synthetic native export with `profile.json`, `rosters.json` and signed rows `1.json` through `72.json`. The large histories are separate inputs. `--check` compares the reference SHA-256 of the ordered action, calldata hash, gas and byte length for each receipt. It excludes timings and destination block hashes. `--receipts` includes local receipt details. Refusal simulations and the changed-key control are separate from the cost totals.

```sh
python -B -m research.scale_points.benchmark work/points ROWS --check --receipts
```

For a separate local deployment, instantiate `PageVote(address(roster))` and register the resulting address and artifact as `PageVote` in the local Lab. The consumer must pin that specific factory and helper. The original factory and proofs remain unchanged.

```python
from tools.r19 import scale_roster
from research.scale_points import measure

scale_roster.populate(lab, profile)
measure.bind(lab, profile)
for epoch in (7, 8):
    scale_roster.prepare(lab, profile, epoch, mixes[epoch])
counts = measure.verify(lab, profile, rows)
```

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
