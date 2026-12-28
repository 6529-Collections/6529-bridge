# Reading 6529 standing on Sepolia

This pilot uses a recording. The [next experiment](stream.md) measures how long a fresh NIC change takes to reach Sepolia.

An Ethereum contract checks whether a wallet qualifies for an invitation that requires at least 31 NIC. At the first checkpoint the wallet qualifies. Two hours later in the test history, its NIC falls by one point. The same wallet still belongs to the same identity, but it no longer qualifies.

| 6529 height | NIC | Qualifies | Total REP | Wallet TDH | Group TDH |
| --- | --- | --- | --- | --- | --- |
| [32](https://sepolia.etherscan.io/tx/0xdf20d731cc7f0d3057a39a1ddba4691b6ad46b9cdde0a04e6151a8e57316c480) | 31 | Yes | 17 | 90,000 | 90,000 |
| [34](https://sepolia.etherscan.io/tx/0xb1dd551220da4835288c15a0200f32bec8abc216670173b7c0ac1007aed06c36) | 30 | No | 17 | 90,000 | 90,000 |

The one wallet makes up the entire group on day 20772. Adding the two TDH figures would count it twice. Both records meet the separate 17 REP threshold. The contract checks historical standing only. It grants no rights, computes no Level and handles no assets.

## What Sepolia checked

The [verifier](https://sepolia.etherscan.io/address/0xb9accd7b6b9e9ce22ac8a05e0cd318375333130f) starts from a fixed parent at height 7. It accepts only slots 432 through 466 from the [signed test history](../../fixtures/r19/checked-schedule/history.json). The constructor pins the ordered roots because anyone can reproduce the six validator keys. The verifier still checks the signatures, voting weights and [checkpoint rules](checkpoints.md). The final input reaches height 42. The last accepted checkpoint is height 34.

The [demo](https://sepolia.etherscan.io/address/0x2daeb6b90762469aedd5db9a45e6a226c5774cf8) checks each record against a single checkpoint. The [identity reader](../../src/r19/IdentityReader.sol) checks the wallet binding and ratings. The [daily reader](../../src/r19/WalletTdhReader.sol) checks the TDH figures. Each record can be written once.

We repeated each call against historical Sepolia state without sending a transaction. The same input failed with `UnknownCheckpoint()` before the verifier accepted the checkpoint and succeeded one Sepolia block later.

| 6529 height | Sepolia block where the call failed | First successful block | Last 6529 slot relayed |
| --- | ---: | ---: | ---: |
| 32 | 12,395,300 | 12,395,301 | 464 |
| 34 | 12,395,302 | 12,395,303 | 466 |

Sepolia provides public execution and transaction receipts. The 6529 side uses recorded test data. The synthetic schedule keeps its original Ethereum input setting. This experiment only sends evidence from 6529 to Sepolia. It tests neither live source consensus nor the validator's Ethereum input. An application that needs current standing still needs a trusted starting point, new checkpoints and a limit on their age.

## Cost of the run

| Operation | Transactions | Gas used |
| --- | ---: | ---: |
| Deploy the verifier, demo and its readers | 2 | 65,091,459 |
| Open the two validator rosters | 2 | 8,143,140 |
| Relay 35 signed blocks | 7 | 61,273,421 |
| Check and store the two records | 2 | 1,348,505 |
| Total | 13 | 135,856,525 |

The 13 receipts total 0.000082088545562958 Sepolia ETH. Testnet fees cannot predict mainnet costs. Applications can share the cost of relaying checkpoints. Reading an existing record off chain needs no transaction.

## Reproduce offline

Use the repository's Foundry and Solidity versions and the Python packages in [the lockfile](../../requirements-ci.lock). From the repository root run

```sh
forge test --offline -j 2 --match-contract SepoliaIdentityTest
forge build --offline --no-cache -j 2 --out work/sepolia-out test/r19/sepolia/SepoliaIdentity.sol
python -B tools/r19/sepolia.py 0xb9accd7b6b9e9ce22ac8a05e0cd318375333130f
```

The [test](../../test/r19/sepolia/SepoliaIdentity.t.sol) changes the local chain ID for this example only. The [encoder](../../tools/r19/sepolia.py) prints the two creation inputs and eleven calls. It never connects to a node or signs anything. Build the [pilot](../../test/r19/sepolia/SepoliaIdentity.sol) as the sole entry point. Compiling other sources together can change how Solidity inlines the daily reader and change the demo's creation bytes.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
