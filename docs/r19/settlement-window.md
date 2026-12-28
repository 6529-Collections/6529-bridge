# Lifetime of a Sepolia observation

A receipt can succeed while leaving an application too little time to act. In the [recovery trial](recovery.md), the contract published 36 NIC when the source checkpoint was already 164 seconds old. The contract allowed 180 seconds. The result expired before we observed finality.

We measured 120 other Sepolia blocks on 23 December 2026. With the same age at inclusion and a minute for the application to act, a 20-minute lifetime would have served 59 of those 120 examples. Thirty minutes would have served all 120. That result concerns a single update. With a new checkpoint every 32 minutes, the same 30-minute lifetime would cover at most 30.77% of the time in this model.

No application lifetime or publishing interval has been adopted. A daily TDH report can name the day it covers. A decision that needs current NIC must also state when a score becomes too old. If the data are unavailable, tell the caller explicitly. An earlier history remains useful for audit.

## What we measured

We requested a recent block about once a minute for two hours from [PublicNode](https://ethereum-sepolia-rpc.publicnode.com) and [dRPC](https://sepolia.drpc.org). When their tips differed, we used the lower common block after checking its hash. We polled the finalized heights about every 30 seconds until both had covered every sample. The final 14 confirmations came after sampling stopped.

- The first sampled block was 12,395,997 and the last was 12,396,540. All 120 later hash checks matched. There were no missing samples or unavailable calls. One of 287 polls showed different finalized heights.
- Twenty distinct finalized heads covered the sample. Consecutive observations often share one event. We have no evidence that the providers use independent infrastructure. These measurements cannot establish independent probabilities or a service guarantee.
- The [offline proof](../../ethproof/sepolia_sample.py) starts with a separately trusted Sepolia beacon checkpoint in committee period 1446. Two 478-seat updates establish the committee handover. A later 478-of-512 update authenticates execution block [12,396,568](https://sepolia.etherscan.io/block/12396568). The proof checks the 120 selected blocks and 20 confirming heads against 784 linked execution headers, reusing the 629 in the [receipt replay](sepolia-proof.md). It authenticates block numbers, hashes and timestamps. It cannot authenticate the observers' clocks.

| Elapsed seconds to the first qualifying poll | Minimum | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: |
| From the included block's timestamp | 790.749 | 990.771 | 1,165.287 | 1,176.970 |
| From the sampler's first sighting | 785.807 | 989.024 | 1,135.717 | 1,164.379 |

Each qualifying poll followed an earlier poll by at most 29.348 seconds. The exact time within that interval is unknown. The timer ends at the poll. It excludes the later hash checks, proof construction and application work.

## One request

We added the pilot's 164 seconds to each measured delay from the block timestamp. We counted a result if it still fit within the trial lifetime at the point of use, including the exact boundary.

| Lifetime from source checkpoint | Immediate read after poll | With one minute to act |
| ---: | ---: | ---: |
| 3 minutes | 0 of 120 | 0 of 120 |
| 15 minutes | 0 of 120 | 0 of 120 |
| 20 minutes | 76 of 120 | 59 of 120 |
| 30 minutes | 120 of 120 | 120 of 120 |

For the slowest case the sum was 164 + 1,176.970 + 60 = 1,400.970 seconds. The 30-minute example left 399.030 seconds. It says nothing about a suitable lifetime for a real identity application.

## A scheduled service

We combined three separate inputs for a sensitivity analysis. They were the pilot age at inclusion, the public block timings above and the [local Validator replay](validator-evidence.md). The 164 seconds came from a different source with a different clock. A real service needs measurements from its own source finality through delivery. No live Validator-to-Sepolia latency follows from this calculation.

For each update we subtract the inclusion age, destination delay and one minute from the lifetime. The positive remainder is the span during which a new request still has time to finish. We divide the sum of these spans by the time between updates times the sample count. Overlap, replacement by newer state, outages and delays in obtaining proofs can reduce actual coverage. A result of 100% in this calculation is only an upper bound.

| Example service | Spacing | Updates per day | Coverage ceiling at 30 minutes | Lifetime to span one full spacing after the slowest poll |
| --- | ---: | ---: | ---: | ---: |
| One daily wallet certificate | 24 hours | 1 | 0.68% | 24 h 23 min 21 s |
| Eight epochs with 300-second devnet slots | 5 h 20 min | 4.5 | 3.08% | 5 h 43 min 21 s |
| Eight epochs with 30-second slots | 32 min | 45 | 30.77% | 55 min 21 s |

Both block examples use eight slots per epoch. The shorter schedule uses the baseline interval in Validator `crates/chain-tx/src/rules.rs`. The actual accelerated lab produced a block every two wall seconds. The contract tests do not use the production schedule.

## What a sponsor would have to cover

The five sets of [local measurements](../../fixtures/r19/delivery.json) contain individual transaction gas, calldata bytes and elapsed microseconds. The timers run from the last local observation and from the end of signing to the first successful contract read. They exclude the source wait, public inclusion and Ethereum finality.

| Example | Mean local Prague gas | Amsterdam data floor per call | Local gas per day | Amsterdam data floor per day |
| --- | ---: | ---: | ---: | ---: |
| Daily wallet certificate | 791,180 | 1,026,968 | 791,180 | 1,026,968 |
| Block TDH at devnet spacing | 762,248 | 1,282,968 | 3,430,116 | 5,773,356 |
| Block NIC at 32-minute spacing | 765,463 | 1,291,160 | 34,445,835 | 58,102,200 |

The local column rounds mean gas up to whole units before multiplying. For a zero-value call to another address with an empty access list, the [Amsterdam calculation](https://github.com/ethereum/execution-specs/blob/16898000911c1e3caa57be08509536c10ae92d3e/src/ethereum/forks/amsterdam/transactions.py#L685-L740) and [gas constants](https://github.com/ethereum/execution-specs/blob/16898000911c1e3caa57be08509536c10ae92d3e/src/ethereum/forks/amsterdam/vm/gas.py) give a minimum of 15,000 plus 64 per calldata byte. For 19,940 bytes that is 1,291,160 gas. Execution can cost more. Do not add this floor to the Prague receipt. Neither column includes deployments, price per gas, failed attempts, provisioning a signer, proving or any operator fee.

At a 20-minute lifetime, paying to publish all 120 updates and serving 59 would cost at least 2,626,089 gas per usable block NIC update under the Amsterdam assumptions. At 15 minutes the denominator is zero. A sponsor that requires finality can decline the job before paying gas if the remaining lifetime cannot cover delivery and use. See [prover funding](prover-economics.md) for how a backup worker changes the budget.

## Repeat the calculation

From the bridge root with its Python dependencies installed, run

```sh
python -B -m ethproof.sepolia_rotation
python -B -m ethproof.sepolia_sample
python -B -m tools.r19.settlement_window fixtures/r19/settlement
python -B -m tools.r19.delivery_budget
python -B -m unittest tools.r19.delivery_budget_test tools.r19.settlement_window_test
```

The scripts use only the checked files. They need no wallet or network connection.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
