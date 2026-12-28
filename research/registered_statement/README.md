# Registered statement for synthetic trial 02b

The [contract](RegisteredStatement.sol) computes two inputs for an execution verifier. It returns the registered guest's initial value and the Keccak digest of the 47 public words. **Solidity does not verify the leanVM proof or authorize the rating.** The separate Rust checker verifies the 182,264-byte proof and reads a direct principal NIC total of 36 from one rater at slot 296.

The trial assumes an independently authenticated BLS history through parent 287 and a finalized checkpoint at 264. The replay opens the registered roles and opening heads under 264 with [NativeEnrollment](../../test/r19/shs/NativeEnrollment.sol). It does not repeat the earlier BLS replay. The statement checks the pinned enrollment, duties, native finality transitions, endpoint preimage and rating path. The execution proof must bind the signed data and actual rating to that state.

This six-member projection covers slots 288 through 328 without gaps. The step at 312 records 296 as finalized with 89,000 of 106,500 weight after one missed vote. The step at 320 uses 87,500 before a late vote adds 19,000. Slot 328 records 312 as finalized. The exercise establishes no application freshness, destination finality or authority to move assets.

## Run the local replay

Use the repository's Python environment, Foundry 1.7.1 and cached Solidity 0.8.37. Supply the existing registered fixture directory, the exact offline Windows checker and a new output directory outside the checkout. The [driver](replay.py) checks SHA-256 pins for all eight fixtures and the executable before building. No input files or executables ship with this example. The local chain is a disposable Prague Anvil instance on loopback with chain ID 31337.

From the checkout root, use a noninteractive runner. The following commands assume the Windows runner and a sibling lab directory.

```powershell
$lab = '../finality/keccak'
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.registered_statement.test_replay
python ../run.py ../.venv/Scripts/python.exe -B -m research.registered_statement.replay --fixtures "$lab/duty/registered" --checker "$lab/check-target/release/duty_index.exe" --out ../finality/registered-review
```

The replay checks formatting, builds both contracts offline and runs five native finality tests, including 256 threshold cases. It compares all fields in the sealed report except local transaction IDs. A successful run writes `results.json` with measurements and control outcomes.

| Check | Expected result |
| --- | --- |
| Public preparation by each of two callers | 360,542 gas for 2,084 bytes |
| Enrollment opening | 132,470 gas for 4,964 bytes |
| Incorrect public inputs | 85 refused by Solidity and Rust |
| Incorrect enrollment inputs | Three refused by NativeEnrollment |
| Plausible statements with changed commitments | Six prepared by Solidity and refused by the Rust proof check |
| Truncated proof | Refused by the Rust proof check |

Preparation excludes deployment, enrollment, earlier history and proof verification. The six plausible changes cover the rating, rater count, typed duties, wire digest, last root and a different slot 312 root with recomputed records. The valid read must match again after all controls.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
