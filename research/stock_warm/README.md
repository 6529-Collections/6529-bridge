# Publish a fresh checkpoint after a year offline

We measured publication time after a relay prepared the authority for the coming day. Each of 12 local alternatives used the same signed synthetic Y history and the same 365 daily preparations. Two ordinary accounts split the work at step 183. The verifier continued to expose the original checkpoint until a publication succeeded.

The early reader had **80 minutes before midnight**. Its latest source slot was 1,051,040. The last required vote window ended at 1,050,984. Scanning, planning and writing all 365 inputs took 67.127 seconds in the first run. We allotted 120 seconds and one transaction every 12 seconds. The last preparation landed five minutes before midnight.

The [incremental reader](../stock_tail/README.md) loaded the midnight prefix separately. After 12, 24 and 36 minutes of protocol time, it processed new cuts. All three took less than two seconds each in both initial runs. The trial assumes sealed data is available at the cut and reserves the rest of a 12-second window for submission and inclusion. It does not model contention or an RPC outage.

## The application clock

Each publication required 720 seconds of native history after its source block. The EVM ran all 12 combinations of the three opportunities and four inclusion delays. We applied [two observations from one Sepolia trial](../../docs/r19/native-status.md) separately to the receipt times. These intervals start at the record block timestamp. They are examples, not forecasts. The second interval includes the first.

| Delay after support | State age at receipt | At finalized execution observation | At completed receipt and state checks |
| ---: | ---: | ---: | ---: |
| 12 s | 12m 12s | 29m 41.743s | 30m 05.141s |
| 24 s | 12m 24s | 29m 53.743s | 30m 17.141s |
| 36 s | 12m 36s | 30m 05.743s | 30m 29.141s |
| 60 s | 13m | 30m 29.743s | 30m 53.141s |

For an application with an inclusive 30-minute limit, the quickest case leaves 18.257 seconds after the finality observation. Repeating the full historical delay would exceed that budget by 5.141 seconds. Fees, app policy, and the age of the underlying daily data are separate. An application can decline a true but stale fact. The bridge can still carry the historical root.

## Setup and publication costs

Initial deployment cost 11,879,126 gas for two contracts. The separate wallet reader cost 2,339,265 gas. All 365 preparations cost 2,307,252,222 gas and 15,626,036 bytes. These are one-time catch-up costs for this experiment. Each branch then made one successful call.

| Epoch | Input bytes | Publication gas |
| ---: | ---: | ---: |
| 131400 | 42,692 | 6,325,621 |
| 131403 | 42,788 | 6,307,032 |
| 131406 | 42,756 | 6,286,065 |

After each success the other caller tried the same input and each earlier available input. All 24 such transactions failed and left the same state. Alternative branches use disposable EVM snapshots of the same prepared state. Their costs must not be added together. The [continuous comparison](../stock_series/README.md) measures actual successive updates. No one received a subsidy in this test.

## Reproduce

Use a fresh directory outside the checkout. From the root with the project Python environment and the verified noninteractive runner, set `PUBLIC` to the sealed Y export and `ARTIFACTS` to the [pinned stock output](../stock_link/README.md). Set `APP` to the matching StateFacts Foundry output. Supply the [day 365](../stock_recovery/README.md) report as `REFERENCE` and the [warm reader](../stock_tail/README.md) output and independent reports as `WARM` and `REFERENCES`. Choose new paths for `EARLY` and `RUN`. Keep 19.75 GiB free. Redirect logs privately.

```text
python -B -m research.stock_warm.prepare PUBLIC EARLY
python -B -m research.stock_warm PUBLIC ARTIFACTS APP REFERENCE EARLY WARM REFERENCES RUN
python -B -m research.stock_warm.audit RUN REFERENCE EARLY WARM REFERENCES
python -B -m unittest -v research.stock_warm.test_window
```

The audit checks 368 common receipts and 36 branch transactions. It reopens their bytes and checks the dates, two senders, support, authority, gas, failure reasons and a separate ordered receipt digest. Set `WARM_AUDIT_ROOT` to the local rehearsal parent to include the retained example in the tests. Only disposable chain 31337 is used.

This trial uses a pinned synthetic bootstrap and six retained entries under rules 1 through 18. It assumes that previously verified source files remain immutable. It does not establish that an old anchor is still suitable for a fresh installation, a mainnet schedule, a production operator policy or an Ethereum finality guarantee.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
