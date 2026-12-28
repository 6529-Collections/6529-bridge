# V29 identity pages and daily weights

This local BLS experiment splits roster installation into steps that different relays can complete. An existing authorized day root must match the full list. Reusing a list also requires both native proofs. The signed verifier publishes checkpoints separately. Partial work grants no voting authority.

[The transforms](transform.py) consume the generated [packed V28 source](../r20_wide/README.md). They form one part of the V29 generator. The generator must bind the full helper set, including Registry at creation nonce ten, to the controller by address and ordered runtime hashes. It sets the new controller address before applying these transforms. The registry and table entry points require the controller context. The signed path must call `d.prepare(rows)` before reading that day's weights in every transaction.

## Transport

[The encoder](payload.py) accepts the original entries in ascending key ID order. All integers below use big-endian bytes.

| Call | Input | Effect |
| --- | --- | --- |
| `stage` | One to 32 rows, each with the compressed key (48 bytes), account (32) and affine coordinates (96) | Validates each encoding and point with the original native verifier. Derives key IDs, checks order and caches immutable identity rows. |
| `register` | Flat compressed key and account pairs, plus a permutation of two-byte indices | Checks every page digest, count, boundary and account order. Stores a directory under the flat pair digest. |
| `install` | Day, pair digest and nine bytes per weight row | Recomputes all native leaves, ordered sum tree, total, active and first weights. Requires the authorized day root. |
| `reuse` | Plan proof, roster proof and the exact new weight rows | Requires the original Rule 20 conditions and the same ordered pairs as the prior authorized day. |

[Identity pages](Identity.sol.inc) start with STOP. Each verified row contains the ID, account and both 48-byte coordinates. Reads restore the two 16-byte zero pads. The directory starts with STOP, a two-byte count and one 20-byte address per page. Its final two-byte indices cover the whole list. Strict ascending order by account and then original position proves uniqueness. With one in-range index per seat, it also proves completeness. Anyone can finish registration from the same bytes.

[Daily rows](Daily.sol.inc) use an eight-byte unsigned weight and one flag byte. The permitted flags are zero for inactive, one for first and two for active. Only active rows earn voting credit. The full opening uses the original tree with unpaired nodes promoted unchanged. Every day before Rule 20 requires this full check. The shortcut preserves the prior observation, activation, schedule, `0c29` version 2 and `0c17` proofs. The only changes to the permit reader are verifier version 29 and the 1,024-seat bound.

A successful installation stores the digest of the exact daily rows. A reader supplies the rows again and the verifier checks length and digest. The cache uses transient storage scoped to the roster's storage slot. A separate presence marker distinguishes missing bytes from a zero-filled list. Each read checks the digest again. The rows must remain available to subsequent relays. The maximum row payload is 9,216 bytes. Registration takes at most 81,920 bytes of pairs and 2,048 bytes of indices before ABI framing.

## Standalone checks

Use the generated V28 packed 256-seat `lab` directory as `$Lab` and the pinned 256f and 1024g origins as `$Archive` and `$Large`. Set `$Scratch` and `$Other` to unused scratch directories outside the inputs and checkout. Run from the repository root with the verified hidden launcher and a dedicated temporary directory. The [runner](edges.py) checks the three source pins and reads only the bootstrap inputs.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_roster.edges $Lab $Archive $Scratch
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_large_roster.edges $Lab $Large $Other --seats 1024
```

All seven [library tests](Edges.sol.inc) passed at both 256 and 1,024 seats. They compare the original root, every point and account, all weights and the account permutation. They also check malformed input, missing pages, repeat submissions, rollback, tied accounts and a 33-row prefix with an odd tail. The separate weight test accepts 1,024 rows, reads the final first-day flag and rejects 1,025. The prefix, tied accounts and weight-only test have no native authority.

The Forge genesis test limits each successful stage, register and install subcall to 16 million gas. Its aggregate includes all those calls plus readback checks. This measures neither complete transaction prices nor signed links. The integrated verifier still relies on native key registration and possession checks, native roster derivation, native execution and the existing finality assumptions.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
