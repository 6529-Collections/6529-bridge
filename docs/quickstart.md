# Local checkpoint publication and settlement

This example runs the Ethereum verifier on a disposable Anvil chain and checks payment on a simulated 6529chain ledger. Start with a recorded proof, a selected bid and an accepted checkpoint at height 296. The objective is to publish height 304 and determine which participants earn a fee.

The demo requires no wallet. Anvil supplies the local Ethereum block used for settlement. The [Ethereum history replay](../ethproof/README.md) tests authentication of a finalized header separately.

## Setup

Use Python 3.12 and Foundry 1.7.1. Keep Anvil on your executable path. Use a fresh Python environment for the [locked packages](../requirements-ci.lock). Install both native Solidity compilers, 0.8.30 for the proof modules and 0.8.37 for the gate and delivery contract. The [Keccak verifier job](../.github/workflows/ci.yml) shows the installation steps. If you keep the compilers outside Foundry's cache, set `SOLC_0_8_30` and `SOLC_0_8_37` to their executable paths.

Check the prerequisites before the first run.

```sh
python -B tools/bridge_demo.py --check
```

It checks package imports, tool versions and hashes of the selected proof packets and table. No compiler build, node or payment runs during this check.

## Read the result

~~~sh
python -B tools/bridge_demo.py
~~~

The demo resets the starting state for each of four cases. The winner quotes 200 $6529 for proving and 180 $6529 for delivery. A successful run prints the checkpoint statement, publication gas and the total paid in each case.

| Case | Ethereum outcome | Change in simulated $6529 balances |
| --- | --- | --- |
| Scheduled | The verifier accepts the proof on time. | The reserve pays 380. |
| Accelerated | The verifier accepts the proof on time. | Requesters pay 380 in total and recover their unused deposits. |
| Late | The verifier accepts the proof at or after the deadline. | Neither worker earns a fee. |
| Timeout | A storage proof establishes an empty delivery slot at the cutoff. | Neither worker earns a fee. |

The [trial](../research/paid_relay/cycle.py) compares the receipt and storage proofs for each delivery. The [native ledger model](../research/paid_relay/native_market.py) checks who gets paid. The demo assumes a selected bid and a trusted Ethereum block. See the [auction rules](../research/paid_relay/BONDED.md) for bond and cleanup payments.

## Compare runs

~~~sh
python -B tools/bridge_demo.py --profile cached --json
python -B tools/bridge_demo.py --verifier-only
~~~

The JSON report separates verifier installation, initial publication, delivery contract installation and the paid update. The verifier-only run checks all three publication routes without simulating balances.

| Local Anvil run under Prague rules | Gas for the paid update | Payment on timely delivery |
| --- | ---: | ---: |
| Default (`choice`) | 5,559,254 | 380 $6529 |
| Cached | 5,535,452 | 380 $6529 |

Both profiles prepare the update and confirm delivery in separate transactions. The [single-call continuation](results/continuation.md) uses state retained during the preceding publication and a different installation. Its gas figure applies to that route. The [proving measurements](../research/paid_relay/STOPWATCH.md) include generation of a fresh proof, which the demo skips.

## If the run stops

* If the prerequisite check fails, confirm the Python environment, Anvil version and both compiler locations. A build can take several minutes.
* For a hash or receipt mismatch, check the Git revision and line endings against a clean checkout. Keep the original fixtures and gas limits intact.
* If Anvil cannot start, check that loopback sockets are available. The demo cannot connect to a node you already run.

For a report, include the commit, mode, profile and first failing check. Keep credentials and machine details out of the report.

[Documentation](README.md)
