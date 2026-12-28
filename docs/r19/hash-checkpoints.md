# Hash signatures over finalized Validator records

Six local Validator processes reproduced the 47 signed source blocks from the [Sepolia recovery trial](recovery.md). Each exported the same three checkpoints. Six separate workers added hash signatures as the blocks finalized. Two Sepolia providers ran the [Solidity check](../../test/r19/sepolia/HashCheckpoint.sol) against the historical blocks. They agreed on both scores and all refusals.

**Scope.** This was a read-only simulation after the original transactions. The deployed contracts still check BLS. The test added no transactions, storage, payments, asset routes or new authority. All processes ran on one host. Anyone can reproduce the keys. The public release has no such signer.

| Native height | NIC | Sepolia block | Result with the extra certificate | Estimated gas including temporary verifier creation |
| ---: | ---: | ---: | --- | ---: |
| 12 | 31 | [12,395,792](https://sepolia.etherscan.io/block/12395792) | Eligible | 12,158,088 |
| 36 | 27 | [12,395,806](https://sepolia.etherscan.io/block/12395806) | No matching observation | — |
| 46 | 36 | [12,395,810](https://sepolia.etherscan.io/block/12395810) | Eligible | 12,002,677 |

PublicNode and dRPC each ran eight calls. At block 12,395,810 both rejected the certificate for height 12, a changed signature, four declared seats and a repeated public key. At block 12,395,812 both refused the expired score. The height 36 certificate verified locally. The original application never stored the score because the observation had already expired.

## What the reader checks

1. The [candidate replay](../../checked_schedule/record.rs) runs the Validator's block checks and state transition. It refuses to export each of the 47 unfinalized tips. The selected records first appear eight slots after their blocks. Each record contains the checkpoint epoch, native time in milliseconds, block root, signed header and 18 state words. All 1,092 bytes match the independent replay. The record alone cannot prove finality.
2. Each [worker](../../tools/r19/hash_checkpoint.py) matches its process's record to the replay and verifies who occupied the seat. Before signing it reserves the height and digest in a local file. Reopening the same request works. A conflicting or partial entry stops the worker. This test assumes one writer per seat, a trusted filesystem and intact journals. It does not handle restored backups or synchronized signature state.
3. The six active seats each carry 90,000 units. The trial requires more than two thirds of 540,000. The registry pins the ordered validator IDs, public keys and weights for the two test days. The entire run requires all six workers for comparison. Five signatures suffice for the reader. Any real roster change needs a new authenticated registry.
4. OpenSSL signs and checks a 32-byte message with pure [SLH-DSA-SHA2-128s](https://csrc.nist.gov/pubs/fips/205/final) and an empty context. The [Rust verifier](../../checked_schedule/pq_verify/src/main.rs) checks all 18 signatures before the tool writes the calls. Each message binds the suite and version, destination chain, feed, application, source network, schedule, roster, registry, epoch, root, height, time and state commitment. This uses the existing experimental [SHA2 verifier](../../src/SLH.sol). It does not test synchronized validator signatures or the SHAKE profile.
5. The reader first requires the current, unexpired observation on the pinned feed. It reconstructs the message from Sepolia state. The caller cannot supply a different height or a fresh delivery time. It checks the roster and seat count before the five signatures.

Each signature takes 7,856 bytes. Five take 39,280 bytes and the complete simulation input took 44,486. The slowest of the six workers took 1.391, 1.266 and 1.157 seconds respectively after reading its record. These figures include local checks and OpenSSL processes. They exclude block production, finality, delivery and the separate Rust check. Measure a persistent verifier and representative rosters before setting [proof fees](prover-economics.md).

## Reproduce offline

First generate `work/recovery-example` using the [recovery instructions](recovery.md#reproduce-offline). Use Python 3.12, OpenSSL 3.5 with SLH support and the bridge dependencies. Point `CLIENT` at a local Validator repository containing the candidate `9ab175db42d7ad4662794851a85cfc6daa25544e` based on public `bd0c6069`. Use that full commit for `COMMIT`. The public base alone lacks the export. Choose new directories for the records and parallel run. Set `CARGO_TARGET_DIR` to an absolute path ending in `work/pq-target` for the two Rust verifier commands only. On Windows append `.exe` to the verifier path.

```sh
python -B checked_schedule/run_record.py CLIENT COMMIT work/recovery-example work/records
cargo +1.96.0 test --offline --locked --release -j 2 --manifest-path checked_schedule/pq_verify/Cargo.toml
cargo +1.96.0 build --offline --locked --release -j 2 --manifest-path checked_schedule/pq_verify/Cargo.toml
forge build test/r19/sepolia/HashCheckpoint.sol --offline -j 2 --out work/qa --cache-path work/qa-cache
python -B -m tools.r19.hash_checkpoint CLIENT COMMIT work/records work/qa/HashCheckpoint.sol/SimulateHashRead.json work/pq-target/release/pq-verify work/shadow
python -B -m unittest tools.r19.hash_checkpoint_test
forge test --offline -j 2 --out work/qa --cache-path work/qa-cache --match-contract HashCheckpointTest
```

The [runner](../../checked_schedule/run_record.py) builds a disposable copy. The parallel run checks all six exports at each height, including a second replay. The height 12 constructor arguments must reproduce the [offline fixture](../../fixtures/r19/hash-checkpoint.abi) exactly. The offline Solidity tests cover the certificate. Checking historical application state separately required archive reads on Sepolia.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
