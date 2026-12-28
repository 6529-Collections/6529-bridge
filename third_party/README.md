# License and source notices

The [Apache License, Version 2.0](../LICENSE) covers 6529 Bridge. The [notice](../NOTICE) identifies included work. Files with their own license identifiers and third-party notices retain those terms.

| Material | Origin and terms |
| --- | --- |
| Markdown link checker and its tests | [6529 Stream](stream/README.md), [Apache 2.0](stream/LICENSE) and [original notice](stream/NOTICE) |
| `P128` modules under [indexed](../research/indexed/README.md) and its [program directory](../research/indexed/program), both `Burst.sol` gates and `cached/Initial.sol` | [leanVMSolidity at 7635bd8](https://github.com/AztecProtocol/leanVMSolidity/tree/7635bd86b9f22c5d21ea753bd7aec0bee889d458/contracts/src). These files retain their MIT identifiers. See the [MIT terms](MIT.txt). |
| leanXMSS bytecode | [Fixture origins and hashes](../fixtures/r19/lean-xmss/README.md) and [upstream MIT notice](../fixtures/r19/lean-xmss/LICENSE-MIT) |
| leanVM signature vector | [Known answer and revision](../fixtures/r19/shs/README.md) and [upstream MIT notice](../fixtures/r19/shs/LICENSE-MIT) |
| [Replay exporter changes](../replay/README.md) | [Apache 2.0](../LICENSE) and the validator attribution in [NOTICE](../NOTICE). The candidate revision and source tree appear in the reproduction instructions. |
| [Finality cases](../fixtures/r19/native/lean-finality.abi) | [Validator source vectors](https://github.com/6529-Collections/6529-validator/blob/bd0c6069bf03b4440a83034741d14a91654fd318/crates/chain-exec/vectors/lean/finality.json) under [Apache 2.0](../LICENSE). The [encoder](../tools/r19/ffg_lean.py) changes the format and selects 70 cases. |
| Quorum proving adapter | [plonky3-solidity-verifier source and revision](../research/quorum_prover/README.md) and [MIT notice](../research/quorum_prover/LICENSE-MIT). The Rust source identifies MIT or Apache 2.0. |

Keep the [MIT terms](MIT.txt) and applicable copyright notices with copies of MIT material. The existing Solidity files identify MIT in their headers. Several experiments check the exact source bytes before compiling. Editing a header changes the file digest and can change compiler metadata.

## Check the source revisions

The [export patch](../replay/export.patch) changes the validator replay example and shared test helpers. The [registry patch](../replay/registry.patch) also changes the authority library. Both are unified diffs. They identify the changed lines relative to the candidate or the first patch. Apply `export.patch` to the candidate first, then apply `registry.patch`.

Compare the eight files named `P128*.sol` with their namesakes in the pinned [upstream directory](https://github.com/AztecProtocol/leanVMSolidity/tree/7635bd86b9f22c5d21ea753bd7aec0bee889d458/contracts/src). In `research/indexed`, the field, Keccak and stage 3 files match byte for byte. The LogUp and WHIR files differ. All three copies under `program` differ.

Three other files share code with the same project. Compare [the cached terminal stage](../research/indexed/cached/Initial.sol) with `P128WhirModule.sol`. Compare both [the gate](../research/indexed/Burst.sol) and [the cached gate](../research/indexed/cached/Burst.sol) with `Stage3Verifier.sol`.

The [file inventory](disclosure.tsv) maps each of the eleven files to its upstream path and records both SHA-256 digests. Three files match and eight differ. The six upstream source files each declare `SPDX-License-Identifier: MIT`. The [source history](https://github.com/AztecProtocol/leanVMSolidity/commits/7635bd86b9f22c5d21ea753bd7aec0bee889d458/contracts/src) credits `zac-williamson`. The pinned revision supplies no separate project license or copyright line for these files. Preserve the file identifiers, [MIT terms](MIT.txt) and [attribution](../NOTICE) with copies. The upstream repository also has test dependencies with their own terms. This distribution omits those dependencies.

The [evidence inventory](../docs/audit/disclosure.md) distinguishes public chain data from synthetic fixtures and separately held inputs.
