# One NETWORK vote and a local counter

The [validator test](network.rs) runs a separate chain using the [checked identity schedule](README.md) as its starting point. It changes three parameters. Version 13 selects Ethereum chain 31337. Version 18 lists a consumption register on line 2 and selects it as the open register. The validator encodes and decodes the schedule, checks all 19 entries and runs the same block checks as the identity chain. The [history](../fixtures/r19/checked-network/history.json) has its own schedule and block roots.

## What happened

| Slot | Result |
| --- | --- |
| 436 | All six validators sign a synthetic Ethereum head at block 32. |
| 437 | An account proof opens the register with the listed runtime hash. |
| 440 | A validator proposes a zero-value call to `increment()` with 100,000 gas. |
| 441 | One transaction carries six direct approvals for all 540,000 units of voting weight. |
| 442 | Execution writes the first CALL to the outbox at height 18. |
| 450 | The validator finalizes height 18. |

The wallet at index 2 in `wallets` pays all four transaction fees from validator rewards. The test adds signed inputs before block construction and reads the resulting state after validation. It exports proofs for the live register, executed proposal, vote bitmap and pending outbox entry.

The [counter test](../test/r19/CheckedNetwork.t.sol) uses a local verifier at a fixed address so the register runtime hash is known before the validator checks the schedule. The test installs the register, account and counter code at the fixture addresses. It checks the register's code against the one-account Ethereum trie and the native record. The call must wait for finality and seven days of notice after acceptance. It expires eight days after the source block. The register emits `Consumed` on local block 96 and the counter increases once.

## Return event

The exported history ends at slot 482. Its `consumed` field holds the expected register log. With `--network-log`, the runner captures the actual emitter, topic and data from Foundry and checks them against those fields. The validator then continues the same chain in memory.

After a gap, slot 618 advances the roster. At slots 619 and 620 the roster signs synthetic Ethereum heads 64 and 96. Head 96 commits to the captured event at the first permitted execution time, seven days after acceptance. The validator processes `ETH_EVENTS` at slot 621. Only then does the pending entry disappear. The cumulative outbox root stays the same, and the validator rejects a second delivery.

The local clock, balances and keys are synthetic. The head attestations establish what the roster signed. The test assumes Ethereum finality and uses synthetic state and receipt roots for the two later heads. It stops after validating the block at slot 621, before that block finalizes. The continuation adds no blocks to the exported Solidity replay.

## Reproduce

From the repository root, replace `CHECKOUT` with the clean disposable validator checkout described in the [setup](README.md). The first command reproduces the exported history. The second also runs the Foundry counter test and returns its log to the validator.

```sh
python checked_schedule/rebuild.py CHECKOUT --network
python checked_schedule/rebuild.py CHECKOUT --network-log
```
