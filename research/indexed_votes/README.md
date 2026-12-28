# Verify one epoch of indexed votes offline

This experiment checks every vote signature for three synthetic rosters. The [stock Validator example](../../checked_schedule/stock_population.py) supplies the roster, committees and voting threshold. The experiment assumes that the test keys belong to the assigned positions. It gives no authority over a Validator, a network or funds.

## Inputs

Use Python 3.12 with the [bridge dependencies](../../requirements.lock) and Rust 1.96.0 with the dependencies from [Cargo.lock](Cargo.lock) in the local Cargo cache. The runner builds offline with two jobs in a temporary directory under `WORK`. It uses two threads to sign or verify the votes.

* `ARCHIVE` is the [leanVM bindings-v0.26.0 source archive](https://github.com/leanEthereum/leanVM/archive/refs/tags/bindings-v0.26.0.tar.gz). The runner checks SHA-256 `b5a60158a1bbd881f43117ffd62b0902be2a51e17eb3000edcae220c322ffb80` and commit `5693a0f899bf77f02e59c567e88c8ac22302555a`. It reads the workspace manifest and the original lean_xmss and keccak256 crates.
* `POPULATION` is the export directory from `checked_schedule.stock_population`. It contains the JSON, binary and position files for 1,000, 2,000 and 4,096 roster positions. The reader checks the files and repeats the roster and committee calculations.
* `VOTES` is the optional export directory from [stock_votes](../../checked_schedule/stock_votes.py). Supply it to compare each signing digest, assigned position, participation count and weight against the synthetic BLS run.
* Choose a directory outside the checkout that only you can access for `WORK`. Use a new empty directory to generate data.

## Generate test data

Run from the bridge root. Replace the uppercase paths with local paths. Omit `--votes VOTES` if you only have the population export.

```text
python -B -m research.indexed_votes WORK --archive ARCHIVE --population POPULATION --votes VOTES --generate-test-only
```

The explicit flag creates a fresh test key for each position. Only public results leave memory. The command checks all signatures and writes `WORK/public-v2` and `WORK/summary.json`. Keep the three printed `signedManifestSha256` values separately. Fresh runs produce different keys, signatures, timings and manifest digests.

## Verify existing data

Use the three saved SHA-256 values as A, B and C in ascending order of roster size. If you received files from someone else, obtain the pins independently. The command never takes them from the adjacent summary.

```text
python -B -m research.indexed_votes WORK --archive ARCHIVE --population POPULATION --pin 1000=A --pin 2000=B --pin 4096=C
python -B -m unittest -v research.indexed_votes.test_indexed_votes
```

The [Python reader](./__init__.py) reconstructs the assignment, vote message, physical leaf and weight for every position. The [Rust program](src/main.rs) checks each raw signature with lean_xmss. The command reports the median time over five verification runs. Timing includes rebuilding messages, checking the assigned positions and counting active weight. It excludes file I/O, compilation, the grant table and the separate Python checks.

The aggregate SHA-256 covers the ASCII bytes `6529.IndexedVotes.Public.v2` followed by the three roster sizes in ascending order. Each size occupies four big-endian bytes followed immediately by the 32 raw bytes of its manifest digest. Each manifest binds its own grant table and eight slot files.

## What the signatures cover

The test starts day 20747 at slot 3208. It uses rule 1, epoch 401 and eight 30-second slots. All three sizes use synthetic heads and checkpoints from the stock vote exercise. The smallest active weight among the first seven slots misses its vote. The lowest roster index breaks ties. All other assigned positions sign once. Only active positions receive weight. The BLS example uses a count of two for one participant. That participant still receives one credit. Slot 3215 votes arrive at 3216 and still use leaf 7.

The test uses one eight-leaf vote key per position. The role 1 message wraps the existing ChainVote digest with [the NativeDuty domain](../../docs/r19/shs-transition.md). The proposal and RANDAO fields contain separate commitments labeled `StockVotes.WithheldRole`. The test supplies no keys or signatures for those roles. It assumes a synthetic activation and schedule. It does not establish enrollment, consensus or finality.

Each `public-v2/SIZE/grants.bin` has 136 bytes per position in roster order. It contains the native key ID (32), vote public key (40), proposal commitment (32) and RANDAO commitment (32). The canonical day grant uses the ABI offset 160, counting the domain word. The reader rejects the earlier 128-byte offset.

Each slot file from `3208.bin` through `3215.bin` contains 2,352-byte records in ascending roster index order. The index and expected leaf each occupy four big-endian bytes. The public key and message each occupy 40 bytes. The original 2,264-byte signature follows, including its four-byte physical leaf. This layout is for local comparisons.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
