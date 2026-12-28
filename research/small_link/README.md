# Contract size limits for the 1,000-seat verifier

The original [SliceLink](../slice_link/README.md) created its state reader in its own constructor. Together they installed 31,292 runtime bytes in one transaction. This experiment divides that work into five separate creations on local chain 31337. Only the link keeps state.

| Contract | Creation input bytes | Runtime bytes | Responsibility |
| --- | ---: | ---: | --- |
| ThousandOpenings | 6,946 | 6,920 | Open participation, finality and randomness under the authenticated root |
| Projection | 7,791 | 7,765 | Rebuild the signed frame, check each slice and extract the terminal result |
| StartCheck | 9,182 | 9,156 | Verify the starting checkpoints and their history |
| FrameCheck | 8,804 | 8,778 | Check a successor, including the native epoch transition before late votes |
| SliceLink | 44,465 | 6,651 | Pin the modules, track verified votes and publish the accepted state |

The link's creation input includes the 768 bytes of constructor arguments and all four module templates. On each deployment, it compares each helper's runtime hash with the compiled template and fixes the addresses permanently. [The module test](check.py) replaces each address with a different helper in turn. All four attempts revert before reading the duty contract. The successful helper deployments also match their compiled runtime hashes.

## Authenticated inputs

The [build](build.py) starts from the frozen signed-slice reader. It keeps the bootstrap domain, predecessor and grant checks and expects [25 role pages](../small_pages/build.py) of 40 seats. The relay still uses the original begin, frame, vote, progress and advance calls. The controller makes typed read-only calls to the pinned helpers. They have no storage or delegated access to the controller.

Each staged head stores the ABI encoding of the same work record as the original link. The controller loads that record itself. A relay cannot supply a replacement. The next frame requires all earlier signatures and their exact committed weight. The last successful vote slice at 320 publishes the selected checkpoint at 296. The [source assumptions](../thousand_link/README.md#assumptions) still apply.

## Repeat the module checks

Use Solidity 0.8.37, Foundry 1.7.1 and the [repository dependencies](../../requirements.txt). From the repository root, use a new external build directory BUILD with a dedicated parent and a fresh JSON path RESULT in that parent.

```sh
python -B -m research.small_link.build BUILD
python -B -m research.small_link.check BUILD RESULT
```

The build uses the Prague target and one optimizer run. It writes the generated Solidity under `BUILD/research/thousand_link` and the artifacts under `BUILD/work/foundry-out`. The [installer](__init__.py) takes the lab handle, duty contract address, bootstrap pin and prior checkpoint. The caller must first complete the authenticated prefix and enrollment.

The module test uses fresh Anvil accounts for zero-value calls. The code lengths alone cannot establish Amsterdam gas use. The full setup and signed delivery need a separate execution of the transaction journal under that fork.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
