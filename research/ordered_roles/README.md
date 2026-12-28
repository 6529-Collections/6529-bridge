# Ordered role keys

The old electorate authorizes the assignment with its finalized registration at slot 264. Any sender can submit the existing registration proof and role pages. A new `complete(bytes order)` call checks all keys before emitting `Ready`. This saves three storage writes per validator. It adds one transaction and delays the manifest until every key passes.

## How the check works

[The generator](build.py) preserves the registration proof, roster, ID order, key ranges, opening heads and immutable role pages. Each page still rejects empty keys. The final check reads the complete installed data. A sender supplies the order of the keys, with two big-endian bytes per position.

For seat `i`, positions `3*i`, `3*i+1` and `3*i+2` select its vote, proposal and RANDAO keys. [OrderedKeys](OrderedKeys.sol) hashes the 40 bytes at each position with Keccak-256. It requires strictly increasing hashes. Visiting an index twice would repeat a hash. Reusing a key at another position would also repeat a hash. With exactly three in-range positions per seat overall, a successful order must cover the entire set.

A failed check writes nothing. Another sender can immediately supply the correct order. A genuinely duplicated key in the finalized assignment has no valid order. Such a registration stays unusable. This experiment has no override, recovery operation or alternative authority.

## Results on chain 31337

| Seats | Earlier gas | Ordered gas | Final check | Final input | Failed attempt |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 117,923,389 | 52,214,954 | 1,348,244 | 6,084 bytes | 1,318,917 |
| 2,000 | 259,005,643 | 127,387,383 | 2,640,961 | 12,068 bytes | 2,611,603 |
| 4,096 | 527,901,271 | 258,159,909 | 5,350,712 | 24,644 bytes | 5,321,353 |

Ordered gas covers the role deployment, any fragment uploads, registration, all pages and the final check. It excludes the separately measured failed attempt, predecessor replay, reader, signed duties and subsequent link. All successful transactions on Anvil under Prague rules stayed below 16 million gas and 125,000 bytes.

The first sender repeated the penultimate position at the end. Its transaction reverted without exposing the manifest or reader. The second sender completed the same enrollment. The checker then refused replay. The [unit probe](probe.py) also tried complete permutations of tables with duplicated key material within a row, across seats and across pages. All three failed.

With the [packed successor weights](reweight.py), Anvil charged these three enrollments 52,225,948, 127,409,040 and 258,201,271 gas. Both prefix variants matched the original grant, openings, role pages and manifest. Each variant checked 27 signed frames covering 7,980 votes, 27 proposals and 27 RANDAO duties. The frame digests and summed weights matched. These are local verification measurements. A reader alone cannot establish native finality.

## Integration

Build the [ordered variant](build.py) in a fresh external directory for each seat count. The builder returns the artifact directory. After installing the corresponding authenticated prefix in a fresh lab, use the matching reader and call the [installer](install.py).

```python
from research.ordered_roles.install import install
from research.descriptor_keys.install import deploy_reader

lab.out = artifacts
manifest = install(lab, archive, size)
pins = deploy_reader(lab, size)
```

For the short prefix with packed weights, call `research.ordered_roles.reweight.build(work, artifacts, size)` before installation. Use its returned directory for both contracts. This variant checks the hash of each packed page against the complete active weight table. Pin the new runtime before connecting any consumer.

The [checks](checks.py) take the closed archive, prefix artifacts, ordered artifacts, prior enrollment receipt, new receipt path, seat count and signed frame profile. Add the pinned parent companion as the final argument for the packed variant. [Trial 07](trial07.py) supplies the additional signed archive and frame pins to the original verifiers in a separate process. The [report](report.py) compares the resulting receipts and source hashes.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
