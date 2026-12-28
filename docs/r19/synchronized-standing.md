# Two hash signature checks on the same identity history

A local Ethereum application read the same sequence of NIC scores under both checks. Switching to synchronized signatures cut gas for the five-signature certificate by about 91%. The full run saved about 20% because the original block relay still did most of the work.

This test uses a local EVM with chain ID 31337. It moves no assets. The [Sepolia contracts](recovery.md) still run their original BLS checks. The experiment changes neither a source vote nor an Ethereum rule.

## What the Validator supplied

The [disk replay](../../checked_schedule/engine.rs) uses the Validator driver, its actual fork choice and its disk store. It starts with seven signed blocks before the 47-block recovery history. The clock, initial anchor, schedule, daily inputs and network traffic come from the test. The driver refuses a premature read at each of three transitions. Each finalized record remains identical after the store closes and reopens.

The [proof comparison](../../checked_schedule/engine_proof.rs) checks ten openings per record. These cover two wallet bindings, two principals, NIC, REP, an absent wallet, finality, metadata and the applied TDH day. All 30 match the original history before and after reopening. The test uses the driver's command inbox for the record. It calls the native proof methods on the finalized state directly. The CLI has separate tests.

The [local reader](../../test/r19/sepolia/CertifiedStanding.sol) checks the original BLS history against 47 fixed block roots. It requires the current finalized root, its exact state commitment and the right roster for that day. Each of the six test seats has 90,000 weight. Five seats exceed two thirds. A different seat sits out each time.

| Height | Checkpoint epoch | Synchronized leaf | NIC | REP | Applied wallet TDH |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 12 | 218 | 0 | 31 | 17 | 90,000 |
| 36 | 230 | 12 | 27 | 17 | 90,000 |
| 46 | 235 | 17 | 36 | 17 | 90,000 |

An extra certificate must cover the feed's exact tip. Advancing the feed makes the last certificate unavailable for current reads. Replaying it cannot restart the clock. Reading a rating requires a separate proof of the binding, principal and score. The wallet opening has a zero day boundary in this fixture. Keep that TDH value as historical evidence only.

## What changed between runs

The [stateless profile](hash-checkpoints.md) uses the SHA2-128s parameters of [SLH-DSA](https://csrc.nist.gov/pubs/fips/205/final). Its public test keys are reproducible. The [synchronized profile](../../test/r19/sepolia/SynchronizedStanding.sol) uses [Ethereum's leanXMSS reference](https://github.com/ethereum/lean-xmss/tree/85ea0cc29991a8fd3a25fc9ccba0f1282253f468). That revision was under audit. Its authors advise against production use. It is an experiment in scheduling and interoperability. The name XMSS does not confer approval under [NIST SP 800-208](https://csrc.nist.gov/pubs/sp/800/208/final).

The synchronized test binds a 40-byte message to a duty. Its first eight bytes are the big-endian checkpoint epoch. The remaining 32 bytes cover the signature profile, destination chain, feed, application, source network, schedule, roster, registered keys, epoch, block root, height, native time and state commitment. Every signer uses a fresh seed for one 32-leaf key. The first epoch is 218. The signer retires each skipped leaf.

The [disposable signer](../../tools/r19/sync_signer.py) flushes the reservation before signing. It refuses a second request for the same leaf, stale indices, a changed journal or a copied signer. An ambiguous write or a failed check retires the key. Process loss discards it. A real installation needs separate custody and an independent durable record of spent positions. A local journal cannot protect a cloned machine. The Solidity verifier checks the assigned index. It cannot observe two signatures that never reach it.

## Transaction gas in a local Prague EVM

Each run had two deployments and 18 calls in separate transactions. The same source blocks, wallet, roster weights and call schedule applied. Both readers gave identical results at all sampled times.

| Work | SLH-DSA | leanXMSS |
| --- | ---: | ---: |
| Deploy feed and application | 11,232,970 | 11,362,995 |
| Two roster updates | 1,998,540 | 1,998,540 |
| Ten block batches | 43,962,636 | 43,962,636 |
| Certify height 12 | 5,429,409 | 490,080 |
| Certify height 36 | 5,456,755 | 490,410 |
| Certify height 46 | 5,444,185 | 491,730 |
| Three score and wallet records | 1,144,464 | 1,144,584 |
| **Total** | **74,668,959** | **59,940,975** |

The certificate calls use 40,420 and 12,036 bytes respectively. The stateless verifier checks key material in calldata. The synchronized reader stores keys at deployment. The comparison includes those design choices. These receipts measure neither signing time nor production prices. The standalone test's block relay also differs from Sepolia's. Do not combine the costs across runs.

## Reproduce the checks

From the bridge repository run the two offline test suites. They read committed public test material, including [the pinned verifier](../../fixtures/r19/lean-xmss/README.md). Foundry's test gas includes setup inside each test. The table above uses individual receipts from a separate local run.

```sh
forge test --offline -j 2 --match-contract CertifiedStandingTest
forge test --offline -j 2 --match-contract SynchronizedStandingTest
python -B -m unittest tools.r19.sync_signer_test
```

For the full comparison follow the [recovery](recovery.md#reproduce-offline) and [signature](hash-checkpoints.md#reproduce-offline) instructions first. Use a fresh output directory. Set `CLIENT` to the local Validator checkout, `COMMIT` to `c11947b582b7626466d4e1b94cc23483ed28ecf3` and `SIGNER` to the pinned upstream `evm/xmss.py` with LF line endings. The client is an unreleased candidate on top of public `bd0c6069`. Use the Rust verifier executable for your platform. None of the following commands uses an RPC.

```sh
python -B checked_schedule/run_engine.py CLIENT COMMIT work/recovery-example work/engine-proof --proofs
forge build --offline -j 2 --out work/standing-out test/r19/sepolia/SynchronizedStanding.sol test/r19/sepolia/CertifiedStanding.sol
python -B -m tools.r19.certified_standing work/shadow/stream work/engine-proof work/pq-target/release/pq-verify
python -B -m tools.r19.synchronized SIGNER work/shadow/stream work/engine-proof
```

The final command checks all 15 signatures against the native records. Use `--create` with a new filename only to try fresh signatures. New keys give a different registry. They cannot replace the checked fixture.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
