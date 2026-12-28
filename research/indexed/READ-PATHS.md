# Read a Keccak checkpoint

A checkpoint lets applications check different records against a single block root. This exercise reads a NIC total and a native finality record at heights 296 and 304. It also checks what happens when the requested record is absent. Both contracts use the same synthetic inputs.

A truncated path cannot count as proof of absence. The ABI tests also check that the target contract rejects oversized offsets and calldata lengths locally with empty revert data. For a length of 2^64 in the memory arguments `frame` and `rEvalLsb`, Solidity returns `Panic(0x41)` during allocation. The trace must end at the target in both cases.

Follow the [local setup](README.md#run-locally). Run these commands from the repository root. The first checks the fixtures. Each remaining command rebuilds eight contracts and starts a fresh local Anvil chain.

```sh
python -B -m unittest research.indexed.test_read_paths
python -B -m research.indexed.read_paths choice
python -B -m research.indexed.read_paths cached
```

## What to expect

Each profile must match all eight creation hashes. The runner reads the deployed program, module addresses and stage settings. It checks the public lookup tables in order and rejects four out-of-range queries. Check the counts below. A wrong return value, event, revert reason or head stops the run.

| Check | Count per profile | Expected result |
| --- | ---: | --- |
| Program pages | 1 for choice, 8 for cached | Each installation emits the expected root and stores the exact bytes once. |
| Opening records | 2 | Each preview leaves storage unchanged. After preparation, the stored ID matches the frame and the event. |
| Terminal configuration matches | 2 | Explicit and default settings consume the same bytes as the gate. |
| Authenticated reads | 15 | NIC equals 36 with one rater. Another subject has no record. The native finality record changes between blocks. |
| Weight reads | 8 | The first, second, omitted and last seats retain their assigned weights. |
| Proof previews | 2 | Both staged proofs verify before publication. Two separate previews with a wrong stage pin return `InvalidPins`. The pending update and head stay unchanged. |
| Preparation refusals | 27 | The verifier rejects the wrong roster, weight, predecessor, frame or packet shape before installing a candidate. |
| Module refusals | 78 | Each invalid preview returns the specified error from the expected contract. |
| Matched module replies | 6 | Direct Keccak, LogUp and AIR calls return the same bytes the gate received at each height. |
| Atomic previews | 6 | Each block gives the expected return bytes for all three keys. A preview leaves the head unchanged. |
| Atomic publications | 2 | A second sender finishes the update. The first read returns a record and the second proves absence. |
| Rejected reads and updates | 35 | The contract returns the expected error for each failed read or update. This count excludes the lookup and proof preview checks above. |
| Mined rollbacks | 10 | Ten of those calls also fail as local transactions. Each leaves the update pending, preserves the head and emits no events. |

The [format checks](conformance.py) replay the nested calls from each successful preview. They also check inputs from a client using the wrong interface, a truncated payload or a nonzero value. For these ABI checks and the LogUp header checks, an empty response counts as a rejection only when the trace confirms an explicit local revert. An RPC error, an invalid opcode or an unrelated nested failure fails the test. The other refusal tests require the exact contract error.

Use `open` with `requireLatest=true` when the application needs the latest published block. After the second update, a proof for height 296 still works with `requireLatest=false`. The oldest allowed timestamp is inclusive in native milliseconds. Raising it by one millisecond above the block time rejects that block even for a historical read.

An authenticated absence returns empty bytes. Using the wrong subject, substituting a proof from the other block or truncating the absence witness reverts. `confirmAndOpen` publishes the block and checks the read together. A failed read rolls back publication, so another sender can still finish it.

## Fixture provenance

These files come from the synthetic 4,096-seat trial 07. The [runner](read_paths.py) checks a SHA-256 digest for each file.

- `fixtures/open-296.bin` and `fixtures/open-304.bin` each store the 740-byte NIC proof followed by the finality proof without its shared 458-byte header. The runner builds a neighboring absence proof from the same siblings.
- `fixtures/weights-07.bin` stores cumulative weights from the second roster as 4,096 unsigned four-byte integers in big-endian order. The total is 4,030,384,128. Both checkpoint claims commit to this exact table.

The original synthetic suffix and roster have these SHA-256 digests.

```text
ef1474c56dc8d75086af50c29e66c9b2c953bd5e6005b6351ba3aee8c6d44352  suffix.json
bea775d424787624263494ba5bf8ac2fe30f1caf137e86a7f30aace085bcc774  rosters.json
```

Only the small extracts are needed. The test inherits the [checkpoint assumptions](README.md). It covers these two roots under the fixed trial authority. It gives no authority over real assets and makes no claim about other networks or record schemas.

[Research index](../README.md)
