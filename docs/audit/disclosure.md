# What the bridge repository contains

The [local checkpoint example](../overview.md) uses synthetic validators. The [historical Ethereum check](../../ethproof/README.md) uses real public headers and receipts. The examples give these records different meanings. A successful replay does not authorize the bridge to act on either network.

The [input guide](inputs.md) maps the [file inventory](../../third_party/disclosure.tsv) to its sources. It explains which results you can reproduce from a clean checkout and which need additional material.

## Evidence a reader can inspect

| Material | What a reader receives | What a reader can check |
| --- | --- | --- |
| [Keccak checkpoints](../../research/indexed/README.md) | Encoded calls, public program data, proof bytes and expected roots | Local verification, duplicate rejection and [delivery costs](../results/continuation.md) |
| [Signing tests](../../fixtures/r19/shs/README.md) | Public role keys, synthetic signatures and registration evidence for selected trials | Which duty, slot, role and roster each trial checks |
| [Paid delivery](../../research/paid_relay/README.md) | Test balances, payment models and selected timing records | Which worker receives credit, which attempts cost gas and which conditions release a refund |
| [Decision replay](../../replay/README.md) | Signed synthetic epochs, registry data, encoded actions and two exporter patches | The [independent reader](../../reader/README.md) checks the exported commitments. Recreating the original export requires the corresponding experimental source. |
| [Ethereum history](../../ethproof/README.md) | A historical beacon update and an unrelated public receipt witness | The bundled replay works offline. A checkout of the pinned public Validator revision adds five receipt tries. |
| [Sepolia experiments](../r19/sepolia.md) | Historical test addresses, transactions, block numbers and costs | What the test contracts recorded. Anyone can correlate these identifiers with public chain history. |

Test keys and deterministic seeds are public inputs to the examples. Anyone can reproduce some of the signing identities. Never fund those identities or reuse them for a new network. A proof can disclose a wallet, a principal and its linked records even if the contract rejects the call. See the [eligibility example](../../fixtures/r19/eligibility/README.md).

## Limits on reproduction

The [test results](../results/checks.md) distinguish checks that run from a checkout from checks that need additional archives. A hash lets a reader compare an input they already have. It does not supply that input.

* The [timing records](../results/continuation.md) cover two completed runs. A reader can submit the saved proofs locally. Fresh proving requires the worker inputs, program table and matching prover build.
* Some long histories and native accounting comparisons require retained synthetic archives or a separate Validator build. Treat their recorded outcomes as historical measurements until you reproduce them.
* The [source notices](../../third_party/README.md) identify the license for each included component. A link to an external program or input does not distribute it with this checkout.

## Before sharing a repository

Review the exact revision and every other branch, tag and historical object that readers would receive. Removing a link or file at the tip leaves its earlier versions in Git. Review the pull requests, comments, workflow logs and attachments separately. Check rights to distribute source excerpts, exporter patches and generated data. Keep operator transcripts and unpublished source outside the shared copy.

The [security policy](../../SECURITY.md) explains how to report a concern. The [community review guide](community-review.md) lists the assumptions a reader can challenge without using live assets.

[Documentation](../README.md)
