# Test the bridge

Read the [testing approach](testing/approach.md) for the properties we check, the evidence for each and the limits of the results.

Start with the [SDK example](../sdk/README.md#run-the-example) to verify a claim locally. For a checkpoint update, run the [Keccak replay](../research/indexed/README.md). For native rewards, use the [paid update](#check-an-actual-paid-update). Foundry exercises the Solidity contracts, including the decision account and asset vaults. These examples use synthetic data. Keep wallets and live endpoints out of these tests.

See [how the test campaigns compare](testing/bridge-benchmark.md) and [which bridge designs informed the work](bridge-design.md).

For proof verification, [measure Keccak coverage](testing/keccak.md) and [check reads at two published roots](../research/indexed/READ-PATHS.md).

## Run the contracts

Use Foundry 1.7.1 with Solidity 0.8.37. The offline commands below look for that compiler in Foundry's local cache. If you installed the compiler elsewhere, check its version and pass its path explicitly, for example `forge test --offline --use /path/to/solc-0.8.37 -j 2 --fuzz-seed 0x6529`. Run from the repository root.

```sh
forge fmt --check
forge test --offline -j 2 --fuzz-seed 0x6529
```

The [Foundry profiles](../foundry.toml) set these campaign sizes. A fuzz test changes the inputs to a single test. An invariant test checks a property after every step of a sequence.

| Profile | Cases per fuzz test | Sequences per invariant | Calls per sequence |
| --- | ---: | ---: | ---: |
| default | 256 | 256 | 128 |
| nightly | 10,000 | 2,000 | 256 |

Use the [nightly workflow](../.github/workflows/nightly.yml) for deeper campaigns. Scheduled jobs run from the default branch. A pull request alone does not start that schedule.

## Replay the earlier decision and identity tests

These tests use different keys and a different finality rule from the [Keccak replay](../research/indexed/README.md). The [decision account](protocol.md) sends 0.1 test ETH and transfers 73 units of a test token. The separate [identity observation](../test/IdentityObservation.t.sol) proves a record without granting permission to spend.

Use Foundry 1.7.1 with Solidity 0.8.37 and a fresh Python 3.12 environment. The [independent reader](../reader/README.md) requires OpenSSL with SLH-DSA-SHA2-128s support. Set `OPENSSL` to its absolute path if needed. Run these commands from the repository root.

```sh
forge build -j 2 --no-cache src
python -B tools/check_build.py
forge test --offline -j 2 --match-contract NativeReplayTest
forge test --offline -j 2 --match-contract IdentityObservationTest
python -m pip install --require-hashes -r requirements-ci.lock
python -B -m reader replay/replay.json --registries replay
python -B tools/encode_replay.py
python -B tools/encode_identity.py
python -B -m ethproof.historical
python -B -m unittest discover -v
```

## Check an actual paid update

The [local demo](quickstart.md) executes the Ethereum verification and checks the resulting delivery record against the [$6529 payment model](../research/paid_relay/native_market.py). The demo sends two transactions for preparation and confirmation. The [single-call continuation](results/continuation.md) uses a different installation that retains state from the previous update. Run the payment tests from the repository root.

~~~sh
python -B -m unittest discover -s research/paid_relay -t .
python -B tools/bridge_demo.py
~~~

Follow a winning bid through [prover selection](../research/paid_relay/BONDED.md) and [settlement](../research/paid_relay/SETTLED.md). The [native balance tests](../research/paid_relay/PAYOUTS.md) used a Rust prototype outside this repository.

For competing updates, run the [state machine](../research/indexed/STATE-MACHINE.md). The [publication checks](testing/publication.md) measure whether the tests catch deliberate changes to what the verifier stores or reports. The [SDK tests](../sdk/TESTING.md) also run the documented offline examples.

## What remains to test

Production review still needs a live estimate of proving costs and demand, and an integrated Validator implementation of funding, bidding and settlement.

For other paths, see the [review checklist](../REVIEWING.md) and [formal checks](../formal/README.md). The payout and publication results do not measure coverage of the proof system or establish its security.

[Documentation](README.md)
