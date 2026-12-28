# Trial 20 ordered roster commitments

**Historical comparison only.** This version commits to the public keys alone. The later signed trial uses schema 2, which also commits to the account paired with every key. A verifier must require the approved schema for its own schedule and refresh the list when those pairs change.

This offline Python reference projects two consecutive native lists into a proposed registration record. [The vectors](vectors.json) include one independent synthetic example and projections of three closed synthetic archives. None of those archives activated Rule 20 or included this record in a signed state.

## Reproduction

Use the [repository dependencies](../../requirements-ci.lock) and run from the checkout root. The first two commands use the public synthetic fixture in this checkout. For the remaining commands set each archive variable to its privately shared closed directory. The reader checks [the file hashes](archives.json) before decoding.

```sh
python -B -m unittest -v research.r20_list.test_codec research.r20_list.test_flags
python -B -m research.r20_list
python -B -m research.r20_list "$TRIAL05" --size 1000
python -B -m research.r20_list "$TRIAL06" --size 2000
python -B -m research.r20_list "$TRIAL07" --size 4096
```

The reader checks the profile, both native `entries-DAY.bin` files and both `roster-DAY.ce` records. All three archive pairs keep the same ordered keys and change the weights. The small example uses the public keys from [the six-seat history](../../fixtures/r19/finality/history.json) with synthetic membership and weights. One seat leaves, two first-day seats join and a surviving seat becomes inactive.

| Vector | Previous seats | Incoming seats | W | X | F |
| --- | ---: | ---: | ---: | ---: | ---: |
| Example | 4 | 5 | 80 | 70 | 5 |
| Trial 05 | 1,000 | 1,000 | 254,872,500 | 254,872,500 | 0 |
| Trial 06 | 2,000 | 2,000 | 980,745,000 | 980,745,000 | 0 |
| Trial 07 | 4,096 | 4,096 | 4,030,384,128 | 4,030,384,128 | 0 |

W includes every seat. X includes active seats and F includes first-day seats. A first-day seat cannot also be active. A zero-weight seat keeps its position and flags in the commitments. The roster must have positive total weight. The trial reader supports up to 4,096 seats and BLS suite 1.

## Bytes

All integers are big-endian. The registration key is `0c29` followed by the activation day as a four-byte integer. The value has exactly 211 bytes.

| Offset | Length | Field |
| ---: | ---: | --- |
| 0 | 4 | `0c290001` |
| 4 | 32 | Previous roster root |
| 36 | 8 | Activation slot |
| 44 | 4 | Day |
| 48 | 32 | Incoming roster root |
| 80 | 32 | Schedule prefix root at the first slot of the fixing epoch |
| 112 | 4 | Rule version at that same slot |
| 116 | 2 | Suite |
| 118 | 4 | Count |
| 122 | 24 | W, X, F in eight bytes each |
| 146 | 1 | Roster flags |
| 147 | 32 | Ordered public key hash |
| 179 | 32 | Ordered weight and flag hash |

The [codec](codec.py) reads a four-byte count and 122 bytes per row. It validates each compressed 48-byte public key and recomputes its native key ID. The [native roster reader](../../tools/r19/population.py) checks strict key ID order and rebuilds the weighted tree, including account IDs. The codec also reconstructs the entire `0c17` record.

## Roster flags

The native roster root omits the roster flag byte. The native `Roster::CAP_INACTIVE` value 1 records a fix without the account cap. It is independent of each seat's active bit. The codec never infers it from the key count, account count, seat flags or a detached flag value. The ordinary list projection uses roster flags zero.

For a flagged list, first authenticate the full 101-byte `0c17` value for that day against the authorized state. Supply those bytes as `expected_ce` to `parse_list(day, entries, expected_ce)` and as `roster_ce` to `verify(key, value, entries, expected, roster_ce=ce)`. The codec compares the entire roster record and requires agreement with the flags in the 211-byte value. Without a roster record, verification refuses a nonzero flag. Flags with `KEPT` (bit 1) or unknown bits are unsupported. This procedure cannot establish finality, accept an unfinalized plan or authorize a deferred transition.

The closed Z audit at slot 37,512 supplied a separate comparison. Day 20758 had six keys and flags zero. Day 20759 had five keys, W and X equal to five, F zero and `CAP_INACTIVE` set. Reconstructing the latter roster from the archived fields produced SHA-256 `3614754626e2579dab5c3991040bb7f4d26b00c4b37052e54871eb336c391465` for its `0c17` bytes. This is an offline roster observation only.

## Ordered hashes

The first hash is Keccak-256 of the concatenated compressed public keys in that same order. The second is Keccak-256 of one nine-byte record per position in order. Each record contains the eight-byte weight and a flag byte with first-day in bit 0 and active in bit 1. Neither hash includes the count. Account changes affect the native root even when these two hashes stay the same.

## Authority boundary

Import `example()` or `projection(archive, size)` from `research.r20_list`. Each returns a transition with `key`, `value`, `previous`, `current` and `expected`. The lists expose `entries`, `ce`, `keys` and `weights`. `decode(key, value)` checks the record shape. The test call `verify(t.key, t.value, t.current.entries, t.expected)` rebuilds the incoming list and compares the exact bytes against the fixture context.

## Fixing time and activation

All examples fix the next roster in epoch 33 of day 20746. The epoch begins at slot 264, at 22:00 UTC. The schedule root and rule version refer to that first slot even if a later block records the fix. The field `schedule_root` retains this meaning in the Python API.

`Activation.at_fix` uses the fixing day's slot duration to count the remaining slots to midnight. Here two hours at five minutes per slot give 24 slots, so the new roster activates at slot 288 on day 20747. The writer needs no future schedule prefix. The reader authenticates successor governance independently when crossing the day boundary.

The example schedule field is the illustrative Keccak-256 of the ASCII label `6529.R20.DerivedListOnly.v1` followed by the network ID and the previous and incoming roster roots, each 32 bytes. This label has no schedule authority. A real reader must independently authenticate the existing roster and the fixing epoch's clock, schedule prefix, rule and suite. It must verify the exact activation day and slot and membership under the registration root of an authorized state. This Python comparison supplies none of that authority and cannot publish a checkpoint.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
