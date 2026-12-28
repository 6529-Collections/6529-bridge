# Verify the Trial 03 roster change offline

One **203,264-byte proof** covers the signed continuation of a synthetic chain through a change from six validators to five. The reader returns **NIC 36 from one rater** for the same principal on both sides of the change. It checks historical state and never advances a checkpoint.

| Block | First recorded as final at slot | Rule | Validators | Total weight |
| ---: | ---: | ---: | ---: | ---: |
| 552 | 568 | 2 | 6 | 106,500 |
| 584 | 600 | 3 | 5 | 90,000 |

The [local Solidity trials](rotation-cost.md) checked the underlying signed evidence separately. **No Ethereum contract verified this proof.** Their gas figures do not price proof verification.

## Run the reader

Use Python 3.12 with LZMA support, Rust and Cargo 1.96.0, and a linker. Set `LEANVM_ARCHIVE` to the local path of the original [leanVM bindings-v0.26.0 source archive](https://github.com/leanEthereum/leanVM/archive/refs/tags/bindings-v0.26.0.tar.gz). Keep the archive outside the checkout. The reader checks the compressed bytes before unpacking. It rejects a repacked archive with a different digest.

Run from the repository root with the toolchain already installed.

```sh
python -B -m research.native_rotation "$LEANVM_ARCHIVE" --check --fixtures fixtures/r19/shs
```

The [runner](../../research/native_rotation/__main__.py) uses a temporary directory, a fresh Cargo home and four local dependencies. Cargo runs offline with the lockfile and two build jobs. The runner checks the complete [expected JSON](../../research/native_rotation/data/expected.json) before printing it. Any failure exits with a nonzero status.

The `--check` tests change the proof, the first NIC total, consensus inputs and both endpoint openings. They also check the exact weight thresholds and the change in voter index. The `--fixtures` option compares the digests of the five original ABI files for the [prior branch](../../tools/r19/rotation_prefix.py) and [signed continuation](../../tools/r19/rotation_frames.py). This comparison does not replay the signatures in those files.

For a standalone check, copy only the [reader directory](../../research/native_rotation/) under `research/` and run from its parent project. The archive is the only external input apart from the toolchain.

```sh
python -B -m research.native_rotation "$LEANVM_ARCHIVE"
```

## What the reader accepts

The trial starts with a separately accepted BLS history through block 287. Its bootstrap digest is `b816f79dd1ae643bcd1c31617a5fadcfaddbb79c99eb041964cda7a6b29050a8`. Block 264 became final at slot 280. The program checks historical openings against the accepted parent. The reader does not establish that parent's authority from genesis.

The [program builder](../../research/native_rotation/program.py) takes the leanXMSS checks from the pinned upstream guest. It adds the physical leaf and raw signature digest to the checked outputs and appends the [trial application](../../research/native_rotation/data/main.bin). That file contains XZ-compressed DSL text starting at `def main()`. The compiler treats it as source for leanVM. It never runs as Python.

The [Rust reader](../../research/native_rotation/src/main.rs) rebuilds 8,388,608 bytecode words. The program identifier is Keccak-256 of `leanvm-v1` followed by those little-endian 64-bit words. The reader checks this identifier before calling `verifier::verify_execution` on the archived transparent WHIR proof. It also checks the six table sizes and log inverse rate 4. It has no prover, signing key or witness file.

| Check | Pinned value |
| --- | --- |
| leanVM revision | `5693a0f899bf77f02e59c567e88c8ac22302555a` |
| Archive SHA-256 | `b5a60158a1bbd881f43117ffd62b0902be2a51e17eb3000edcae220c322ffb80` |
| Rebuilt guest SHA-256 | `eb40b22d1d4b9deb248a1b913775a95c52ad27636a6163c0b5186b2a40d8ecbb` |
| Program Fiat–Shamir IV | `9dc50f4b8d2fdb66c0284fcba4faf06737f7696d86802b67eed3c0fc6bea9716` |
| Public input Keccak-256 | `24690cd1aca7b2caafe17db658223d9a2170ccd1fe0dc6a545e4d73cbe002916` |
| [Proof](../../research/native_rotation/data/proof.bin) SHA-256 | `519600e14bd509632fe0fa4174d3c5829a9632b8d76305ac29df3291b4f71add` |

The public input hashes the 119 consecutive big-endian words in [public.bin](../../research/native_rotation/data/public.bin). Word numbers start at zero.

| Words | Contents |
| --- | --- |
| 0–9 | Trial domain, network, bootstrap, activation, schedule, three rule prefixes, SHS configuration and parent at 287 |
| 10–19 | Three roster roots, two sets of grant, opening and manifest digests, and parent at 575 |
| 20–31 | NIC path and two padded values, duty and vote counts, claim and signature digests, assignments, finality digest, eligibility mask and two vote weights |
| 32–76 | Checkpoint roots for epochs 33 through 77 |
| 77–118 | Seed mixes for epochs 36 through 77 |

## Which checks happen outside the proof

The guest checks 329 proposals, 329 RANDAO reveals and 240 votes in slots 288 through 616. Each signature's first four bytes must encode the duty slot minus the key's first slot, in big-endian order. The guest checks the registered roster (`0x0c17`) and role keys (`0x0c28`) under each outgoing state. Block 552 commits the incoming list before the change at slot 576. The list drops one validator, changes one weight and replaces all five remaining validators' role keys. No separate bridge signatures enter the proof.

The [host consensus code](../../research/native_rotation/src/native.rs) reconstructs the weighted rosters, proposer and committee draws, participation by key ID, and finality transitions. It compares the assignment digest and the digest of all 330 finality records with the public words. Both the proof and these host checks are required.

At slot 311 one voter missed a duty. The remaining 88,000 exceeded 71,000. At the change of day, 90,000 supported the old target before the epoch step. The vote from slot 575 added 16,500 **after** the step at 576. It raised the old weight to 106,500 and gave the new epoch no credit. That voter moved from index 3 to index 2.

At slots 576 and 608, Rule 3 selects proposers in account order. At slot 616 the first complete participation window spans epochs 70 through 73. The host matches identities across the rotation and finds all five eligible. The guest authenticates 701 participation records and 83 absences under `0x0c19` over the full trial.

The [claim reader](../../research/native_rotation/src/read.rs) rebuilds each block root from an [18-word opening](../../research/native_rotation/data/endpoints.abi) and compares it with the proven checkpoint. It derives the exact `0x0704` principal rating path for NIC with a zero category. It decodes a signed 128-bit total and an unsigned 64-bit rater count. These records describe a direct rating. They give no evidence of current standing, wallet control or asset ownership.

The program fixes the trial's idle blocks, attendance and one-slot vote delay. It does not execute arbitrary transactions, derive the economic reasons for the roster change or handle gaps. The BLS prefix remains an assumption. This experiment provides no certification of privacy or post-quantum security.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
