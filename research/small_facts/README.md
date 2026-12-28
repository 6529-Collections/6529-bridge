# Smaller StateFacts deployments for the 1,000-seat trial

The original StateFacts runtime measured 10,533 bytes. A closed Amsterdam simulation charged 16,505,174 gas for deployment. Reducing optimizer runs from 200 to one left 10,456 bytes, still above the 9,750-byte target. Sharing proof verification with a new helper brought the largest reader deployment down to **8,690 runtime bytes**. This adds a deployment and increases Prague gas. Combined Amsterdam execution needs its own measurements.

## What changed

The [generator](change.py) derives the reader from [StateFacts](../../test/r19/state/StateFacts.sol). All four calls to `StateProof.verify` now use [ProofOpening](ProofOpening.sol) through a static call. The helper runs the unchanged [StateProof library](../../src/r19/StateProof.sol). It returns the relative offset and length of the verified bytes. The reader slices its original proof with checked bounds. Callers cannot supply a helper, an offset or a separate replacement record during a read.

The new constructor takes the bridge address, expected bootstrap and deployed helper. It checks the helper code hash against the compiled runtime and stores its address as an immutable. The helper has no storage, mutable target, external dependency or delegated execution. The reader still authenticates the snapshot, cross-checks the state root and metadata, and decodes typed records under the original rules. Existing read functions and error selectors remain identical. The [NIC consumer](../shs_quorum/QuorumRead.sol) retains its creation code, runtime template and constructor.

The installer accepts an existing local Lab, its independently verified link address and that link's own pin. Set `lab.out` to the generated `out` directory, then call `research.small_facts.install(lab, link_address, pin)`. It deploys ProofOpening, StateFacts and QuorumRead in that order. Any deployment order or address changes require new runtime pins for contracts with immutable addresses.

## Prague results

The [replay](replay.py) uses a sealed journal of 104 transactions on a fresh loopback chain. It replaces the original two consumer deployments with three, redirects the unchanged application calldata and requires all other gas amounts and success states to match. Every submission retains its original 16 million gas limit.

| Deployment | Runtime bytes | Creation input bytes | Gas |
| --- | ---: | ---: | ---: |
| Original StateFacts | 10,533 | 10,938 | 2,339,204 |
| Original QuorumRead | 1,836 | 2,526 | 467,470 |
| New ProofOpening | 2,508 | 2,534 | 595,620 |
| New StateFacts | 8,690 | 11,710 | 1,985,973 |
| New QuorumRead | 1,836 | 2,526 | 467,458 |

The setup total rose from 2,806,674 to 3,049,051 gas. This excludes the separate link and roster deployments. The reader constructor includes the helper code for the hash check, which explains the larger creation input. Its deployed runtime excludes that code.

The final delivery rose from 2,746,852 to 2,750,909 gas. The 46 successful update transactions together used 125,884,120 gas. The historical NIC result was 36 from one rater. The application read the exact key through `value` at Rule 2. The general `rating` method still refused that rule with `UnsupportedRule`. All 21 expected transaction refusals remained refusals, including incorrect NIC, rater count and claim bytes.

The [test project](fixtures.py) copies the original test source dependencies to a new directory, points its fixture reads back to the same files and provides the extra constructor argument. All 44 existing reader tests and the additional incorrect-helper test passed. The helper and reader creation bytes matched the standalone build. No checkpoint or admission rule changed.

## Reproduce locally

Run in the bridge checkout with cached Solidity 0.8.37, Foundry, original synthetic fixtures, frozen reader artifacts and the sealed 1,000-seat journal. Use new labels for the build and test directories. The build checks the original artifact hashes, original bytecode and consumer APIs and uses the same Prague compiler settings with IR and 200 optimizer runs. All output stays under `../finality/small-facts`. The commands stop on low disk headroom.

```powershell
forge fmt --check research/small_facts/ProofOpening.sol
python -B -m research.small_facts verify
python -B -m research.small_facts.replay verify
python -B -m research.small_facts.fixtures tests2
```

The build writes `StateFacts.sol`, `measurements.json` and the three deployment artifacts. The local replay writes `prague.json`. The test run writes `test.log` under its own label. Keep the artifacts and journal internal.

[Deployment and transaction limits](../signatures.md#deployment-and-transaction-limits) · [Research index](../README.md)
