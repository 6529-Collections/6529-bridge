# Check the origin of the review inputs

The two [Keccak replays](../../research/indexed/README.md) use saved proofs for a synthetic roster of 4,096 seats. The [Sepolia sample](../r19/settlement-window.md) records observations of real public blocks. An operator can verify a block timestamp from chain evidence. The time a particular observer first saw that block comes from the observer's own clock.

## Check the files

From the root of a checkout or a fresh source archive, run this command with Python 3.12 before installing dependencies or compiling contracts.

```sh
python -B tools/check_disclosure.py
```

The [checker](../../tools/check_disclosure.py) compares the listed bytes with the [inventory](../../third_party/disclosure.tsv). In Git it selects tracked paths and reads their working copies. In an extracted archive it looks at all paths. Compiler output can introduce extra JSON files. The inventory covers the evidence formats, Rust helpers, patches, selected upstream sources and license texts. It omits most application source and prose. A matching digest establishes file identity. It cannot establish authorship, safety or permission to use a live wallet.

When changing an input, review the original source, changed bytes and any links between records. Update the group and SHA-256 digest in the same change. For an `aztec` row, compare the named file at the pinned revision and record its original digest separately. The offline checker checks the local bytes and source path. It does not fetch upstream files.

## Read the groups

| Group | What the files contain |
| --- | --- |
| `aztec` | [Verifier modules and gates](../../third_party/README.md) with local and upstream paths and hashes. Equal digests identify unmodified files. |
| `bridge` | Bridge test inputs, synthetic histories, proofs, local contract helpers and measurements. A fixture can contain a test address also used in a public trial. |
| `native` | Rust helpers for generation, replay and comparison. Some require a separate client revision. |
| `patch` | Changes to three Validator files. Apply the export patch before the registry patch. |
| `validator` | A selection from the public Validator finality vectors in Ethereum ABI format. |
| `ethereum` | The [Ethereum beacon and receipt examples](../../ethproof/README.md). |
| `sepolia` | Historical headers, receipts, committee updates and account or storage proofs for public testnet blocks. |
| `observations` | Public endpoint names, sample configuration and local timings for the Sepolia sample. |
| `leanvm`, `leanxmss` | The upstream known answer, experimental verifier bytecode and MIT notices. |
| `prover`, `stream`, `terms` | Rust proving adapter, documentation tools and license records. See the [source notices](../../third_party/README.md). |
| `build` | Compiler snapshots, package metadata, configuration and measurement limits. |

## Links between records

* The [membership example](../../fixtures/r19/eligibility/README.md) binds several test wallets to a principal. Even a refused claim can expose the binding in the call data.
* [Sepolia transactions](../r19/sepolia.md) link senders, block times and contract addresses to recorded test identities and standing. The [status trial](../r19/native-status.md) also uses a synthetic wallet. These values describe the test histories. They establish no person's standing on a live network.
* [Proof of sample inclusion](../../ethproof/sepolia_sample.py) checks block numbers, hashes and timestamps. The observations include head readings and polling times. Do not use them to identify a submitter.
* The [signed duty trials](../../fixtures/r19/shs/README.md) include public role keys, signatures and roster data. The [payment trials](../../research/paid_relay/SETTLED.md) show simulated earnings, costs and refunds in test units. The figures give no claim to real assets.

## Inputs required for independent reproduction

You can verify the saved commitments with the [decision reader](../../reader/README.md) included here. Rebuilding the [original export](../../replay/README.md) requires an experimental Validator checkout. Its workspace and authority library declare Apache 2.0. The two patches identify changes to the example, test support and authority library. They do not contain that checkout. The [public Validator revision](https://github.com/6529-Collections/6529-validator/tree/bd0c6069bf03b4440a83034741d14a91654fd318) lacks the experimental `chain-pq` crate.

To repeat the six experiments below, check whether you have the listed inputs. Some of the cited revisions exist only in development copies of the Validator repository.

| Experiment | Additional input |
| --- | --- |
| [Hash checkpoints](../r19/hash-checkpoints.md) | Candidate with the checkpoint export |
| [Daily keys](../r19/daily-keys.md) | Wallet generator and synthetic daily inputs |
| [Validator evidence](../r19/validator-evidence.md) | Development build with authenticated local export |
| [State costs](../r19/state-costs.md) | Offline roster probe and native inputs |
| [Delayed delivery](../r19/delayed.md) | Signed prefix and native exporter |
| [Previous checkpoint](../r19/previous.md) | Development client with the optional local relay feature |

For fresh Keccak proving, the saved proof alone cannot reproduce the [worker timings](../results/continuation.md). That requires the matching prover build, program data and original worker inputs. The [community review guide](community-review.md) describes the checks you can run without them.

[Documentation](../README.md)
