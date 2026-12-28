# Ordered key and account pairs

A consumer that reuses account assignments for proposer selection benefits from a commitment to the ordered pairs. The [existing roster root](../r20_list/README.md) already binds every account. Rebuilding that root from the complete list remains a way to validate the account assignments. The proposed second format lets a reader recognize an unchanged pair list even when weights change.

This offline experiment compares two schemas. The comparisons below are projections. A separate [signed synthetic trial](#signed-synthetic-trial) uses the second schema on one test network. The original inputs, older encodings and signatures remain unchanged.

## Exact comparison

Both values are 211 bytes under the same `0c29 || dayBE32` key. The four-byte tag becomes `0c290002`. Bytes 147 through 178 contain Keccak-256 of the following concatenation in ascending native key ID order.

```text
pubkey48[0] || account32[0] || pubkey48[1] || account32[1] || ...
```

The hash has no count, padding or intermediate row digests. The second hash still commits to the nine-byte weight and flags records. The account order for a special proposer draw does not change the storage order. The [candidate codec](codec.py) accepts only version two. The independent comparison reconstructs version one and checks the existing reference value for each case. See the [frozen comparisons](comparisons.json) for the native roots, column Keccak digests and SHA-256 of each CE value.

| Case | Keys unchanged | Pairs unchanged | Weights and flags unchanged |
| --- | --- | --- | --- |
| New disjoint list | No | No | No |
| Same list on a new day | Yes | Yes | Yes |
| Account alone changes | Yes | No | Yes |
| Weight alone changes | Yes | Yes | No |
| Member departure and additions | No | No | No |
| CAP_INACTIVE only | Yes | Yes | Yes |
| Signed day-one v1 input | Yes | Yes | Yes |
| Trials 05, 06 and 07 | Yes | Yes | No |

The account control assigns seat zero to seat one's account. With seat zero as primary and all four seats eligible, the weight available to a backup drops from 99 to 77. The test isolates the exclusion rule. It supplies no authorization transaction or signed draw. The native root changes and the original key and weight hashes remain identical. The test compares two lists for the same day to isolate this effect because the native root also binds the day.

## When the pair list matters

The inspected Validator source is the `v23relay08` snapshot. The paths below are relative to `crates/chain-exec/src/consensus`.

- `roster.rs` lines 135–216 commit to the account in each leaf and check strict key order, key IDs, account count, flags and totals. The key ID derives from the public key alone.
- `auth.rs` lines 34–37, 853–867 and 1057–1099 allow a named key to move under the applicable binding rules. A dropped key can transfer after the two-day delay and other authorization checks. The same key ID therefore gives no general guarantee of the same account tomorrow.
- `committees.rs` lines 114–125, 266–282 and 482–575 use the rules at the first slot of the epoch. With the proposer window enabled, the roster slot every fourth epoch walks the full roster in account order, breaking ties by key ID. That slot is the first under Rule 3 and the second from Rule 4. Other primary draws use key ID order. With a backup time, the backup draw removes every key of the primary's account. A zero remaining weight leaves no backup.

| File | SHA-256 |
| --- | --- |
| `roster.rs` | `58d45c69ad8beb2a48564a17f6deb644c1fb7721cc5567f62fbb66cad36f95d5` |
| `auth.rs` | `a8c7dd5da747c10f5fde31fe01866d4e5199175949ab661715ed2cb3711fa79d` |
| `committees.rs` | `d3e806ccba0c875663317de8ee6de611c3570588e01128fd9f8704db9aa5b34c` |

The extra opening data costs 32 bytes per position if a consumer previously needed only keys. That adds 32,000, 64,000 and 131,072 bytes respectively on a full opening at the three archive sizes. No extra column bytes are needed when the consumer already has both fields. A changed pair digest requires fresh account data. A consumer that only checks votes loses the ability to validate a key-only opening directly against the first digest. These are raw byte counts. Calldata overhead, storage, execution gas and availability depend on the reader and its cache policy.

## Offline use

Use the [repository dependencies](../../requirements-ci.lock). Run from the checkout root. The first two commands use synthetic fixtures already in the repository. For the last command, set each variable to the corresponding closed archive directory.

```sh
python -B -m unittest -v research.r20_bindings.test_codec research.r20_bindings.test_opening
python -B -m research.r20_bindings
python -B -m research.r20_bindings --day1 "$DAY1" --trial05 "$TRIAL05" --trial06 "$TRIAL06" --trial07 "$TRIAL07"
```

The [archive pins](../r20_list/archives.json) cover the five inputs per roster projection at 1,000, 2,000 and 4,096 seats. The [day-one reader](day.py) pins the 414-file manifest and opening at slot 264. It uses the [signed archive reader](../r20_native/day1.py) and [opening audit](../r20/day_one_check.py). The Rule 1 comparison requires the exact signed version-one record with SHA-256 `02a8fafd6dcc7713398214229d7f9de31c7b1f07626dc2ff36a3142d5ae25c40`. Rule version and CE schema are distinct.

Import `compare`, `examples`, `day1`, `decode`, `encode` and `verify` from `research.r20_bindings`. `compare(t)` accepts a verified transition and returns `previous`, `current`, `v1` and `v2`. Each column set exposes `roster`, `pairs`, `pairs_hash`, `keys_hash` and `weights_hash`. `verify(key, value, entries, expected, roster_ce=ce)` reconstructs the candidate from the canonical list and the independently supplied context. CAP_INACTIVE requires the matching full roster record. KEPT and unknown flags remain unsupported. The sample substitutes a synthetic roster CE.

The caller must authenticate the fixing state, schedule and registration and enforce finality separately. A replayed projection does not establish native adoption or confer authority. This comparison runs no signing, signature replay, publication or Ethereum transaction.

## Checking two openings against a finalized observation

The [opening checker](opening.py) consumes a previously accepted [observation](../r20/FinalizedArchive.sol) and two binary native state proofs. The caller independently pins the source verifier, clock and schedule. Read `accepted` from the pinned archive for that block root. Computing it from the submitted observation would only test consistency.

```python
from research.r20_bindings import open_finalized

columns = open_finalized(
    observation,
    plan_proof,
    roster_proof,
    entries,
    expected,
    accepted=accepted,
    network=network,
    verifier_version=20,
)
```

`expected` is a [fixing context](../r20_list/codec.py) with the old roster root, activation slot, day, prefix and rule at the first slot of the fixing epoch, and signature suite. Use the authenticated schedule for these inputs. The default clock starts at UTC day 20746, with 300-second slots and a 22:00 UTC fix. The generic rule is 20. Old-roster support has to finish before the midnight activation slot. The native replay checks any successor schedule separately.

The checker requires both `0c29 0002` and `0c17 0001` under the same registration root and the same block. It reconstructs the roster and both commitments from the count-prefixed entries. The unit tests model the archive using synthetic state trees, including negative cases for mixed blocks, wrong schema, mismatched lists and late support.

For membership alone, import `member_v2` from `research.r20_bindings.opening`. Call it with the binary proof, the 32-byte fields hash, 18 state words and the six-byte day key. It returns the full 211-byte value, including its tag. The caller must already have authenticated those header fields and the state. The existing version-one checker still handles the roster opening.

## Signed synthetic trial

Use the closed six-seat archive and the corresponding local verifier receipt. Both are external inputs. The [reader](day2.py) checks the pre-vote [profile and ABI pins](day2_pin.py). It uses the [native importer](../r20_native/day2.py) for the sealed genesis and 344 blocks. The only Rule 1 exception in `open_finalized` requires the pinned network, its exact fixing context and the observed V24 commitment. The rule at midnight is 2. The fixing record still carries Rule 1.

```sh
python -B -m research.r20_bindings.day2 "$DAY2"
python -B -m research.r20_bindings.day2 "$DAY2" --receipt "$V24"
python -B -m research.r20_bindings.day2_controls "$DAY2" "$V24"
```

The two day-20747 records were absent at slot 263. The checker opens both at every slot from 264 through 344 and requires identical values. The old roster finalized the slot-264 state in the native finality record at 280. The V24 observation covers support through 287. At 288 the successor roster and the new prefix both became current. The system operation at 240 changed all six weights. Total and active weight each rose from 106,500 to 135,000. First weight and roster flags were zero on both days. The 480 ordered pair bytes remained identical.

| Evidence | Digest |
| --- | --- |
| 446-file manifest SHA-256 | `a4490b6246bab14abf125a3b49653f687296a67ff9d59ac65e9d40261df2c870` |
| 211-byte plan SHA-256 | `e8a00391216ae064e5838edec687123b37d6ee945b6872a0dfffabbc46ece90e` |
| Pair column Keccak-256 | `a1ed5a6825e5eb100494286abc86877437a8ebfa78efa6da6b89bfda300e47ef` |
| New weight column Keccak-256 | `22efbaef5ad870586384348e2aff35ec5dbea807e80ce0cd6318c955460bd431` |
| Local receipt SHA-256 | `00f8eee888a3358a1ff6b37f131861e354c09434e830b7259028189975c1af35` |
| V24 observation Keccak-256 | `e82afa6cce0900cbb135a5d905280c7045a0acf6e62a67a14b1eb684623a079e` |

Import `audit`, `read_receipt` and `check_observation` from `research.r20_bindings.day2`. The first checks native record openings. The second returns the decoded observation and stored commitment. `check_observation(directory, observation, accepted=stored)` compares all 15 fields and returns the current columns. The controls change each field with a recomputed digest, remove the accepted digest, reuse the old list and substitute each proof for the other. The signed block verification and finality replay are separate. This offline comparison grants no authority to the receipt file.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
