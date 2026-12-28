# Validator processes, relay recovery and NIC expiry

A 6529 devnet kept producing signed blocks while the relay to Sepolia stopped. The [application](https://sepolia.etherscan.io/address/0xdabc784acf30035a23aeaa9f52e69ac4c42ed3f0) stopped answering when its last verified score expired. On restart, the relay checked its earlier transactions and continued from the next batch. The [offline Sepolia proof](sepolia-proof.md) checks the receipts, fees and scores against a later finalized block.

| Source NIC | Age at the relevant Sepolia block | Application result |
| ---: | ---: | --- |
| 31 | 112 seconds | [Eligible](https://sepolia.etherscan.io/tx/0x55b0e60147ef5fbf5cf023e8f3f5dd553f08c3b3d437838f70e38e1c0d5f0f21), then expired during the outage |
| 27 | 184 seconds | [Checkpoint arrived](https://sepolia.etherscan.io/tx/0xc280e4c35b09655414936a2feec6f214c5e5960ca720b84c360520dacf269985) too late to publish a score |
| 36 | 164 seconds | [Eligible again](https://sepolia.etherscan.io/tx/0x0b90be497fc32e4d37ddc7eeda4d1a33ad1c16d142bc7fc5d44e8174326580da), with 16 seconds left |

Both planned restarts ran automatically. Skipping the expired 27 NIC observation required operator intervention on Sepolia. A subsequent local replay of the same block times skipped it automatically.

## Agreement across processes

Each of six [validator processes](../../checked_schedule/nodes.rs) reconstructed the same synthetic parent at height 7. From slot 432 each process retained one test signer, maintained its own state and took its own voting and proposing turns. The selected proposer collected committee votes, signed the block and published its bytes. The others applied the block to their local states. A [seventh process](../../checked_schedule/observer.rs) checked the same blocks without voting.

All seven processes agreed on 47 blocks. Each voter signed 23 votes. The six proposers signed 7, 7, 9, 7, 8 and 9 blocks respectively.

One machine hosted all processes. They used the same validator code and exchanged files through a local directory. Node zero paced the clock. The next slot waited for all six processes to agree. The trial measured a relay outage. It cannot establish progress after losing a validator or partitioning a network. Anyone can reproduce the synthetic keys. Only the fixed publisher can advance the [Sepolia feed](https://sepolia.etherscan.io/address/0xee9007523e856838716b1625321c1d615b003047).

## Score expiry

The [reader](../../test/r19/sepolia/FreshNic.sol) takes the source time from a verified identity proof. At deployment we mapped slot 432 to 10:45:36 UTC on 23 December 2026. Each native hour advances this test clock by eight seconds. This mapping and the 180-second limit are experiment settings. A production app needs a trusted clock and a policy for how old a checkpoint it can use.

A score must belong to the latest accepted checkpoint. The app rejects a future score and refuses to store or return a score older than 180 seconds. A delayed delivery cannot renew it. The check uses the Sepolia block timestamp. Changes become visible when a block arrives.

The first accepted score came from slot 436, scheduled for 10:46:08 UTC. It expired after 10:49:08 UTC. Block [12,395,795](https://sepolia.etherscan.io/block/12395795) still returned 31 NIC. At [12,395,796](https://sepolia.etherscan.io/block/12395796) the same call returned the `Expired()` error. An app must distinguish an unavailable score from a score below its threshold.

## State retained across interruptions

The first worker exited after recording the [initial score](https://sepolia.etherscan.io/tx/0x55b0e60147ef5fbf5cf023e8f3f5dd553f08c3b3d437838f70e38e1c0d5f0f21). The supervisor deliberately waited for expiry before starting a second worker. That worker submitted [slots 445 to 450](https://sepolia.etherscan.io/tx/0x49025942267c8dc0081e41c5d36de7de8e11ec369877c071ef816de816dffd78) and exited before saving the receipt. The third worker found the saved transaction hash, waited for that receipt and continued at slot 451.

The [recovery code](../../tools/r19/recovery.py) reconstructs unsigned inputs and compares the recorded prefix with transaction data, receipts and canonical block hashes. A pending receipt stops delivery until the worker can confirm it. A different history requires investigation. The supervisor retries temporary exits within a limit. A permanent error stops the run. This trial did not exercise a dropped transaction or a chain reorganization.

## Catch-up sequence

The score fell to 27 in slot 450. By the time the relay reached slot 468, the latest accepted checkpoint covered slot 460. At block 12,395,806 the contract refused the proof during gas estimation. The worker stopped. The operator resumed from the 13 confirmed transactions, omitted that observation and raised the testnet priority fee for the remaining calls. All signed source blocks still went through the verifier.

The score rose to 36 at slot 468. Block 12,395,810 recorded the proof from slot 470. The application returned 36 in that block and the next. At block 12,395,812 it returned `Expired()` again. Neither score stayed usable through Sepolia consensus finality. An application that waits for finality needs a different timing policy.

The revised worker compares the timestamp of each confirmed relay batch against its checkpoint's deadline before preparing an observation. It omits observations that have already expired. A proof can still expire while its own transaction waits for inclusion.

The 16 receipts total 138,226,338 gas and 0.000074412545583186 Sepolia ETH. Only 539,566 gas went to recording scores. Deployment used 47,034,428 gas. The two roster calls and ten block batches used 90,652,344 gas.

Two Sepolia providers first reported the final score transaction as finalized 1,026.794 seconds after the change request. We sampled about every 12 seconds. The source included the change after 7.928 seconds and finalized it after 71.903 seconds. The client verified the proof on Sepolia after 179.029 seconds and read the score after 189.424 seconds. These elapsed times start with the change request. The contract measures age from the later checkpoint time. See the [hash signature trial](hash-checkpoints.md) for the additional checks on these same blocks.

## Reproduce offline

Use the [pinned validator and toolchain](stream.md#reproduce-offline). Replace `CHECKOUT` with the validator path. Choose a new output directory. The zero interval removes wall-clock waiting from the local run.

```sh
python -B checked_schedule/run_stream.py CHECKOUT work/recovery-example --nodes --last 478 --interval-ms 0 --change 450 27 --change 468 36
forge build --offline --no-cache -j 2 --out work/recovery-out test/r19/sepolia/FreshNic.sol
python -B -m tools.r19.recovery work/recovery-example 0xee9007523e856838716b1625321c1d615b003047 1798022736
python -B -m tools.r19.recovery work/recovery-example 0xee9007523e856838716b1625321c1d615b003047 1798022736 --observed-timing
python -B -m unittest tools.r19.recovery_test
forge test --offline -j 2 --match-contract FreshNicTest
```

The first encoder run prints all 17 proposed calls. With `--observed-timing` the encoder uses the measured batch times to reproduce the 16 mined inputs. Neither run needs Ethereum access. The separate testnet operator ran the signer, transaction journal and receipt checks. To run the validators continuously, omit `--last` and use `--interval-ms 8000`. Create an empty `STOP` file in the output directory to finish. The encoder covers slots 432 through 478.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
