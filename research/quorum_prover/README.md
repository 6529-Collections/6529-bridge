# Reproduce the Trial 02b quorum proofs

This experiment checks the native vote weights for the registered synthetic checkpoint at slot 296. It covers six active validators with no first-day weight. The proof has no authority on its own. The [bridge](../shs_quorum/QuorumLink.sol) must still authenticate the roster, signed duties, first inclusions, source and target, block history and finality records.

## Run the offline check

Start in the bridge checkout with Python 3.12, the [project dependencies](../../requirements.txt) and a Rust toolchain that supports edition 2024. The tested compiler was Rust 1.96.0. Supply an extracted copy of [plonky3-solidity-verifier at 95c6543](https://github.com/hisoka-io/plonky3-solidity-verifier/tree/95c6543fc3f200bcfdf3631935617ece4a768398) with the original LF file bytes. Cargo needs the crates from that revision's `prover/Cargo.lock` in its offline cache or a configured local vendor directory.

Replace `UPSTREAM` with that source directory and `APP` with a new directory outside both checkouts. The parent of `APP` must exist. Run the following command once per output directory.

```sh
python -B -m research.quorum_prover UPSTREAM APP
```

[prepare.py](prepare.py) checks the [13 input files](upstream.sha256) by SHA-256 before copying. The driver runs Cargo with `--offline --locked --release -j 2`. It uses no keys, sends no transactions and leaves the upstream source unchanged.

A successful run ends with `Both verifier sources, three proofs and five arithmetic rejections matched.` The five expected failures each print `verify failed` from Rust. The Python reference also requires the arithmetic comparison to reject after verifying the rest of each transcript. A build error fails the run.

## What to compare

The [fixture reader](fixture.py) derives 17 unsigned 32-bit words. It checks the [roster](../../fixtures/r19/shs/prefix-02.abi) and [selected link](../../fixtures/r19/shs/links-02.abi). The inputs are six active weights, W, X, F, four masks and four tallies. The masks cover the two prior epochs, timely votes through slot 319 and the carry at slot 320.

The [arithmetic constraints](air.rs) require W and X to equal the sum of the six weights and F to equal zero. Here the weights sum to 106,500. Each mask consumes one bit per seat. The carry must be disjoint from timely votes. Each of the first three tallies must exceed two thirds of W. A 32-bit decomposition of `3 * tally - 2 * W - 1` enforces strict inequality. The 19,000 late weight raises 87,500 to 106,500 only after the boundary.

| Directory in APP | Rows | Proof bytes | Expected result |
| --- | ---: | ---: | --- |
| `tiny` | 64 | 65,512 | Registered roster |
| `test` | 1,024 | 108,584 | Same statement |
| `checks/other_roster` | 64 | 65,928 | Valid arithmetic on different weights |

[The driver](__main__.py) checks the exact SHA-256 of each decoded proof, both Solidity sources and the shared symbolic constraints. The [independent compiler](../shs_quorum/prover.py) can read `APP` directly. Generated Solidity uses the archived CRLF bytes on every host. The upstream field and challenger libraries retain LF. The controls require rejection of equality at each quorum check, duplicate credit and premature carry.

## Parameters and source

Both traces use Goldilocks with a cubic extension, Keccak commitments and challenger, 21 queries, blowup 256 and 20 bits of query work. The fixed seeds reproduce public fixtures and provide no confidentiality. This experiment makes no production security claim.

The adapter replaces the example statements, removes the unused field and example dependencies, and updates the generator's documentation strings. It preserves the upstream proving and verification routines. The stock Goldilocks crate still compiles its transitive Poseidon dependencies. The application uses Keccak for hashing.

The upstream code is available under [MIT](LICENSE-MIT) or Apache-2.0. The adapter copies both licenses and the upstream notice to `APP`.

## Exercise a change of validators

Use the same build to generate the [four rotation proofs](rotation.py).

```sh
python -B -m research.quorum_prover.rotation APP
```

The first two proofs describe the six outgoing validators. The third and fourth describe five incoming validators. The caller must require an empty sixth position on the second day. The constraints alone cannot authenticate the number of validators. The [Ethereum rotation test](../quorum_rotation/README.md) checks enrollment, both sets of duties and the order in which voting weight takes effect.

[Proof composition](../signatures.md#proof-composition) · [Research index](../README.md)
