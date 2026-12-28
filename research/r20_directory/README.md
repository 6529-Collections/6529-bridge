# V37 registered committee lookup

The signed-window tests compared fourteen original native aggregate votes with V36. The controller path and the existing public helper returned the same vote digests, source and target fields and participant masks at both 256 and 1,024 seats.

## Integration

Apply [transform.py](transform.py) to the generated V36 tree. Use `host` for R20Medium.sol, `evidence` for R20Evidence.sol and `roster` for R20Roster.sol before assigning the enclosing version and helper hashes. On the 1,024-seat reference tree Sign compiled to 9,616 bytes and R20Evidence to 9,223 bytes. The controller wire format, stored list layout, bootstrap, continuation, signature gate and [V36 unit-count fold](../r20_unit/Fold.sol.inc) stay in place.

The signed path sends the exact two-byte big-endian committee positions to a new controller-only `R20Evidence.directoryVote` call. Its arguments are the raw vote, affine signature point, network, roster root, directory, seat count and positions. The existing public `voteEvidence` still accepts an array of keys. Both helpers share the V36 header checks, digest and final verification. The array-returning internal committee helper remains available.

- Sign derives the positions from the same native shuffle and interval. It requires the identity source and current day to agree on seat count and directory. Neither address nor positions come from a new relay input.
- [Directory.sol.inc](Directory.sol.inc) checks directory shape and seat count, bounds every position including absent voters, and checks that each used page contains the entire coordinate range. Stage and register still validate the ordered identities and individual points. Registration and authorized installation remain prerequisites.
- A positive count copies the original two 48-byte coordinates in one read and restores their two leading pads. Its exact unsigned 16-bit count occupies the scalar word. An all-zero vote fails. The V36 fold still handles registered unit counts. Non-unit counts retain their full MSM inputs.
- The checked participant bitmap flows back to Sign. The existing active-weight and first-inclusion logic reads the same position bytes. The last index read ends at the last byte of the slice.

## Offline verification

Run from the checkout root with a V36 evidence directory containing `c1024`, `c256`, `direct1024` and `direct256`. Supply a fresh scratch directory outside the checkout. Use the hidden runner with task-local temporary storage and captured output.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_directory.check $Unit36 $Scratch
```

[check.py](check.py) checks the sealed build, run and calldata digests and projects the seven E264 support frames of each branch. It compares the frame commitments and affine points. [DirectoryTest.sol.inc](DirectoryTest.sol.inc) stages and registers the original keys, installs both native list roots and opens the two seed mixes under the parent at slot 279. The test places the original SigGate runtime at its fixed address and checks its code hash. Forge simulates the controller as caller for both helpers. These tests compare helper outputs. The enclosing signed replay measures transaction gas and verifies endpoint publication.

Twelve tests passed. The controls cover changed count two, a missing signer against the same signature, all-zero counts, invalid caller, bad directory dimensions, odd byte length and an out-of-range absent voter. Additional byte comparisons exercise short final slices and mixed counts 0, 1, 2 and 65,535 using the verified rows. Those altered count vectors test packing and rejection without new signatures.

| Seats | Projected bytes | Fixture SHA-256 |
| ---: | ---: | --- |
| 256 | 76,096 | `a650b22ad28ff2c8c79cee422812b1e6331ff57456cc1b2a5341983316cacc68` |
| 1,024 | 284,128 | `984100c84bae196c5fe59a9fb725b907935c1054ff12bfbd8f488ec06e74c880` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
