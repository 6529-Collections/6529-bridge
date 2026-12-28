# Replay gateway and escrow logs through the validator

Run the [offline replay](replay.py) from the bridge root. Use a disposable source tree of the public validator at `bd0c6069bf03b4440a83034741d14a91654fd318`. Install Python 3.10 or later, Foundry 1.7.1 and Rust 1.96.0 first. Cache Solidity 0.8.37 and the locked Cargo dependencies before going offline.

```sh
python -B tools/r19/return_events/replay.py VALIDATOR_CHECKOUT
```

The script adds a temporary test under `crates/chain-node/tests` and removes it on exit. It compares a fresh Forge capture with the [gateway logs](../../../fixtures/r19/return-events/logs.json) and [escrow logs](../../../fixtures/r19/return-events/escrow.json). It runs [the node test](main.rs) on the fresh bytes. The optional `--write` flag replaces both fixtures after a successful replay.

## Ethereum inputs

The Foundry test runs the [gateway example](../../../fixtures/r19/gateway/README.md) and the [ETH escrow](../../../src/r19/Escrow.sol) in two independent histories on chain 31337. Forge supplies each emitting address, all topics and the data. The test checks the number of logs for each simulated block. The script assigns positions in emission order, counting the admission and token events before it selects the listed contracts. It assumes no other sources of logs.

## Currency gateway

| Block | Unix seconds | Logs in the validator input |
| --- | --- | --- |
| 100 | 1800000000 | Gateway cap and minimum at indices 1 and 2 |
| 101 | 1800604788 | Register consumption at index 0, twelve seconds before expiry |
| 102 | 1800604800 | Gateway burn for return at index 1 |

The validator starts with synthetic LIVE lines and the gateway example's assumed head at 99. Its test helper commits head 100 directly and dispatches both limit reports. In the default run, the native lock of 100 base units reproduces the application, registration, outbox and Ethereum input roots in the gateway's fixed proof.

## Shared checks

The local Rule Set 19 profile uses a network ID of 32 bytes of value 7. Each run copies the synthetic listings into the rule parameters and uses a two-block grid with a one-head window. The default signing cutoff of 1799971200 rejects the test heads. The test extends the cutoff to 1801209600 only in its local profile. Both the rule and bridge parameter checks pass.

Four synthetic keys of equal weight sign each attested head and its event root. A missing log range prevents signing. The node aggregates the signatures. Each run also tries a separate history with no consumption. Complete empty coverage at expiry allows exactly one refund to the holder.

For the gateway the validator commits head 102 after local expiry. While delivery is incomplete, register coverage remains at block 100. The test rejects a refund, an altered log and reversed delivery. Two ETH_EVENTS items settle the mint and return 15 units. The store closes and reopens after head commitment and after each item. Each replayed item fails. The resulting native lock and wrapped supply both equal 85 units.

The two-event root is `0x7ee10a66a555773ddfe296daf7bd4c33067c8775ac7f30eda81c0b67f0872099`. The default run ends at Ethereum input root `0x315e3a4822aef9b66c52f55968c188baa4e0422da84e98d08761c151dc86fdaa`.

## ETH escrow

The [escrow replay](escrow.rs) checks the admission proof against the original fixture state. It starts the event list at block 98 with synthetic header hashes. The node signs both ranges. The first covers blocks 99 and 100. The second covers 101 and 102.

| Block | Unix seconds | Logs from listed contracts |
| --- | --- | --- |
| 99 | 1800001200 | Escrow cap and minimum at indices 1 and 2 |
| 100 | 1800001212 | Deposit of 100 units at index 0 |
| 102 | 1800002012 | Register consumption at index 0 and payment at index 1 |

The first ETH_EVENTS item credits the depositor once. The validator runs BALANCE_TRANSFER for 40 and the recipient calls BRIDGE_BURN for 15. The withdrawal is the only outbox entry in this history. The test pins its root on Ethereum and checks it against the validator output. The register consumes the entry and the escrow pays 15. Only the register event passes the role filter for the second ETH_EVENTS item.

Delivery resumes after local expiry. The validator burns the held 15 units. Balances of 60 and 25 match the 85 left in escrow. The store reopens after the deposit, after head 102 and after settlement. Replay cannot credit or settle twice. The default run ends at Ethereum input root `0x698774a820c722a525088d4777682ae291c2829cc32aa0a6ccad460b7bfd6f9d`.

## Check the receipt chains

Install the [Ethereum proof dependencies](../../../ethproof/requirements.txt) in the Python environment before this optional run.

```sh
python -B tools/r19/return_events/replay.py VALIDATOR_CHECKOUT --receipts
```

The [receipt builder](../../../outbox/receipts.py) packs the Forge logs into seven synthetic Osaka blocks across the two histories. Each block carries two placeholder transactions and two receipts. Escrow block 101 has no logs. The separate beacon example checks the same receipt roots on its own clock and headers. It cannot finalize these block hashes.

The [validator receipt test](verify.rs) pins the final hash of each chain at block 102. It uses the public validator's `ethverify-b` crate to verify every header link and decode the headers under a local Osaka registry with the same 1801209600 cutoff. It rebuilds the transaction and receipt tries, checks the blooms and matches every listed log and position. The test also checks that missing transactions, missing receipts and a broken header link fail. Only after these checks does the node replay use the matching header fields and logs.

The gateway proof still describes the original head at 100. The new header changes the Ethereum input and application roots. The test requires both differences and the same outbox root. The fixed proof provides no state authentication for the replacement history. The no-consumption branches still use separate assumed empty readings.

| Run with receipt checks | Final Ethereum input root |
| --- | --- |
| Gateway | `0x062297664a23a33fb057d9dfcbf7f6eecec64b8ee6be48e091c4ab1dd6c2eadf` |
| Escrow | `0xe7c8a00c13e3907cfb3fd3553aa63a283ff3566292ab70f79b6323191f88d4b0` |

## Remaining assumptions

The test supplies the native checkpoint, roster, contract listings, Ethereum headers and finalized readings. It assumes Ethereum consensus and native finality. The default run also assumes receipt inclusion. The validator uses its existing handler test world without a full block producer or fees. Each restart reloads application state from a fresh file store. The rule profile, list accumulators and relay input stay in memory.
