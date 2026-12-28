# Use wallet evidence after 365 handovers

A fresh checkpoint can carry an older daily TDH calculation. An application can set a separate maximum age for each. This experiment publishes a [checkpoint after a year](../stock_warm/README.md) and reads two facts through the local StateFacts contract.

At each of three signed Rule 18 checkpoints the synthetic wallet had TDH 1. Its consolidated holding also had TDH 1 and covered one wallet. The address binding was provably absent at all three roots. The application returns no principal and leaves NIC unknown. A malformed or missing proof is an error.

## Measured application calls

Each measurement is a zero-value transaction in a disposable local EVM. Gas includes input costs. An off-chain reader can use the same bytes in a read-only call. Publication and setup are separate [expenses](../stock_warm/README.md).

| Call | Input bytes | Epoch 131400 gas | Epoch 131403 gas | Epoch 131406 gas |
| --- | ---: | ---: | ---: | ---: |
| Check wallet TDH | 2,404 | 102,650 | 102,638 | 102,626 |
| Confirm absent binding | 1,124 | 73,035 | 73,023 | 73,011 |
| Reject previous root | 2,404 | 93,490 | 93,460 | 93,430 |
| Reject unused proof | 1,924 | 83,467 | 83,431 | 83,419 |

The [reader](application.py) queries the exact publication block, verifies the returned bytes and compares its estimate with the measured TDH charge. It then repeats the publication on a disposable copy of the prepared state to measure the four calls. It checks the sender, input, gas, state and time of that repeated publication. The replay runs all measurements after the original branches because a reverted block can affect the simulator's next fee estimate. This preserves all 368 common and 36 alternative receipts. The 12 repeated publications and 48 application calls are separate measurements.

## What an application would accept

A [sample policy](policy.py) requires at least one unit of wallet TDH, at most one day between the native checkpoint and its daily calculation, and a checkpoint at most 30 minutes old when used. Each checkpoint is on day 21,111. All three use day 21,110. Requiring same-day holdings or two units excludes this wallet in every case.

The 12 cases combine three roots with four waits for inclusion. All qualify at receipt. Adding 1,049.743 seconds for finality leaves six eligible. Using 1,073.141 seconds from inclusion to completed checks leaves none. Even the fastest case misses the limit by 5.141 seconds. These delays come from a separate Sepolia observation. They illustrate timing choices and carry no guarantee about future finality. The application policy is local. This trial does not change consensus.

## Repeat the comparison

Use the [warm replay inputs](../stock_warm/README.md#reproduce) and the same versions of the simulator and contracts. Use a new RUN directory outside the checkout. REFERENCES also needs the sealed wallet manifest, its daily export and both JSON proofs for all three epochs. The trusted manifest SHA-256 for this trial is `7c997e2796047938bbabb32a0acb78dbb39c558deda16662f5e7c50be50eeb75`. Use it as PIN in the commands below. Use the project environment and the verified noninteractive runner. Save the logs outside the checkout. For the optional tests set `WALLET_EVIDENCE_ROOT` to the local rehearsal folder containing `stock-consumer/run03`, the warm and tail reports and `stock-retarget-inputs`.

```text
python -B -m unittest -v research.stock_consumer.test_policy research.stock_consumer.test_observation
python -B -m research.stock_consumer PUBLIC ARTIFACTS APP REFERENCE EARLY WARM REFERENCES RUN --manifest-sha256 PIN
python -B -m research.stock_consumer PUBLIC ARTIFACTS APP REFERENCE EARLY WARM REFERENCES RUN --manifest-sha256 PIN --verify
```

The offline check verifies the original ordered receipt digest, reopens the wallet and binding evidence, reconstructs calldata and results and checks the timing decisions. It also compares an ordered digest covering the readouts, repeated publications, all 48 charges and receipt identifiers. Use only the pinned synthetic inputs. These tests assume the same prior anchor and six retained validators as the warm trial. They establish no live identity, issuance right or production trust policy.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
