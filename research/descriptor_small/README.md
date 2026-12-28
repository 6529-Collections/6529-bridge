# Registered 02b descriptor check

[SmallDescriptor](SmallDescriptor.sol) computes the public input for nine synthetic frames at slots 312 through 320. Both paths returned `0x4e188208ad7c336858c1cdaf0de4f9b0aeb453cf1a2f98c2f7a12db15b7e199e`.

| Local Prague operation | Gas | Call bytes |
| --- | ---: | ---: |
| Digest from supplied branch inputs | 485,456 | 1,572 |
| Read-only projection including the digest | 1,179,929 | 22,436 |
| Original signed ShsLink update | 3,121,654 | 78,500 |

The first two rows are alternatives. The projection checks ancestry, participation and realized finality under the six-validator fixture. Neither calculation verifies the 24 signatures or advances a checkpoint. Only the original update authenticated height 296. A separate StateFacts read returned NIC 36 from one rater.

**The proof runs off-chain.** The [checker command](offline.py) verifies the indexed signatures, sidecar descriptors and detached proposal hashes against the calculated statement. The 154,600 proof bytes alone have a Prague calldata floor of 6,106,060 gas before transaction bases. The table excludes setup and proof verification. It gives no combined cost for a proof-based update.

## Reproduce

Use the [checkout prerequisites](../../README.md) with Foundry 1.7.1 and Solidity 0.8.37. Run from the repository root. The tests use repository fixtures alone. For the full comparison, supply the independent review files.

- `ARCHIVE` is the original registered 02b `suffix.json` with SHA-256 `e0fff55a545a4287d25ab4de064693927a0dcd908a2e4f15bbd030bbe911db16`.
- `PROFILE` contains the [pinned](statement.py) files `02b.json`, `02b.expected` and `02b.sig`. The separate verifier needs `02b.proof` and the exact Windows executable `CHECKER`. [The offline command](offline.py) checks both file hashes and the guest program identifier.
- `REFERENCE` contains the archived Foundry artifacts for BlsWindow, TrialDuties, ShsLink and StateFacts under `Name.sol/Name.json`. The [replay](./__main__.py) pins their hashes. The checkout's ShsLink build differs from the measured artifact. Use the archived files to reproduce the original gas comparison.
- Set `WORK` to a fresh directory outside this checkout.

```sh
python -B -m unittest -v research.descriptor_small.test_statement
forge build --offline -j 2 --out "$WORK/calculator" --cache-path "$WORK/cache" research/descriptor_small/SmallDescriptor.sol
python -B -m research.descriptor_small "$ARCHIVE" "$PROFILE" "$WORK/calculator" "$WORK/paired" --reference "$REFERENCE"
python -B -m research.descriptor_small.offline "$WORK/paired" "$CHECKER" "$PROFILE/02b.proof"
```

The replay starts disposable Anvil on chain 31337. It writes `results.json` and the 6,216-byte `input.bin` after checking all 80 refusal cases. The offline command accepts the proof twice and rejects a changed proposal hash and a truncated proof. No chain receives the proof. The experiment assumes the registered synthetic prefix and its gapless schedule. It does not establish general source execution, fork choice or destination finality.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
