# V38 first-inclusion tally and weight transport

[transform.py](transform.py) accepts the generated V37 controller through `host(text)` and its roster library through `roster(text)`. Pass `rows=False` to both functions to measure the new tally with V37 row transport. The default enables both changes. The enclosing generator assigns the version and code hashes.

## What changes

[Tally.sol.inc](Tally.sol.inc) advances a two-byte position offset for each low bit of the verified vote mask. For each set bit, it checks the index bound, looks up the roster word and skips an entry already present. A first inclusion sets the roster bit even when the key contributes zero weight. It adds the full uint64 weight exactly once when the row carries the active flag. The accumulator covers at most 128 uint64 values and checks the final width before conversion. The caller retains the choice of prior or current vote set and the native source and target checks.

The combined build keeps the externally supplied row bytes in the same controller packet. Route authenticates them against the selected day. Internal calls then forward the bytes through Checks or Resume to Sign and Window. Each reader checks the actual roster count, exact nine-byte record length and stored Keccak digest. The row loader copies into a padded buffer for the last record. This replaces the transient word stores and repeated word loads. The prior storage layout, outer calldata, memo, scope inputs, permutation and signed verification rules stay intact.

The helper selectors inside the combined build change together. Resumption checks the work day against the selected day. Frame verification checks the voter and actor days agree. The existing authority, head, cursor, tail and observation checks still apply. Both primary and backup draws use the same authenticated memory rows during one proposer selection. No row data is recovered from a relayer-supplied memo.

## Differential check

Use the sealed V37 1,024-seat build directory containing `build.json` and `lab`, the [V36 evidence inputs](../r20_directory/README.md) and a fresh external scratch path. Run from the checkout root with a hidden launch, child-local temporary directory and captured output.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_tally.check $Build37 $Unit36 $Scratch
```

[check.py](check.py) checks exact input digests and extracts the V37 loop into the test baseline. [TallyTest.sol.inc](TallyTest.sol.inc) uses the two enrolled lists from the signed rehearsal, including registration and list-root checks. A deterministic committee sequence exercises every position. The tests compare first inclusion and repeated visits under both variants with V37 and compare native and account-order weighted draws. Additional vectors cover empty and partial masks, inactive and first flags, zero and maximum weights, duplicates, out-of-bounds positions, excess participant bits and altered row shape or content.

All twelve tests passed at 256 and 1,024 seats combined. This suite compares library behavior. Signed controller replay, restart and transaction measurements belong to the enclosing run.

| Generated module | Tally with V37 transport, bytes | Combined, bytes |
| --- | ---: | ---: |
| Checks | 9,031 | 9,200 |
| Resume | 9,435 | 9,565 |
| Route | 5,153 | 5,104 |
| Sign | 9,580 | 9,394 |
| Window | 9,786 | 10,022 |

The sizes use the supplied 1,024-seat V37 source tree and compiler settings before the enclosing build updates the version and pins.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
