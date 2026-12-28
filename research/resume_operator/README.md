# Recover from a stopped operator

A fresh operator finished a **365-day recovery** without paying again for any of the first 182 preparations. It obtained another copy of the same signed history and discovered the next step on the verifier. An intervening publication changed the result in a separate 30-day run. Publishing day 7 forced the replacement to prove days 8 through 30 again.

These are local Prague receipts for the synthetic [marker](../long_link/README.md). The exercise tests scheduling and cost. It assumes an independently selected bootstrap, an available copy of the evidence and continued native finality safety. It cannot show that a real trust window stays open, that production signers remain available or that live delivery meets a deadline.

## What to do after an interruption

The [scheduler](schedule.py) checks the selected verifier, helper, evidence checker, bootstrap, network and 18 schedule roots. It reads the published checkpoint and computes its scope independently. Each preparation requires a valid predecessor in that scope. A binary search of public progress finds the last contiguous preparation up to the requested day.

* **Current** means the chain has already reached the target. Stop without acquiring the archive or sending another transaction.
* **Waiting** means neither pinned archive loaded. Restore access to a complete source and read progress again. No transaction is needed.
* **Lost** means the test transport stopped after a valid preview. A preview cannot establish delivery. The replacement checks what the verifier accepted.
* **Published** means the scheduler checked the result against the archive, including the published roster history. A stale attempt triggers a new search. A changed scope can invalidate earlier work.

The rehearsal uses fresh processes with separate memory and two unlocked test callers. The [local driver](lab.py) gives each process only its target, seat, public input paths and a dedicated pipe to a temporary loopback Anvil. It keeps a delayed request for the race. The replacement cannot read that request or the earlier operator's plan. The controller injects a stop, waits for a quiet interval and starts the replacement automatically. This controlled delay does not model a failure detector or a public mempool.

## Measured outcomes

[Results](results.json) cover all transactions, including the rejected attempts. The totals in this table exclude the two deployment transactions that cost 11,635,446 gas in each run. Bytes count transaction input only.

| Days | Successful calls | Gas for successful calls | Reverted calls | Revert gas | Total gas | Total bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 | 55 | 406,408,492 | 2 | 2,344,030 | 408,752,522 | 2,160,036 |
| 365 | 366 | 3,083,854,782 | 1 | 1,219,420 | 3,085,074,202 | 14,416,700 |

**Day 30.** The first caller prepared 12 days. With both archives unavailable a new process waited without spending gas. Given the packed fallback, the replacement reproduced the delayed day-13 input and delivered it. The first caller's late duplicate reverted for 1,218,790 gas. The replacement finished the 30 preparations. A fresh process using the first seat published day 7 between the replacement's day-30 preview and delivery. The stale transaction reverted for 1,125,240 gas. A preview using the new scope also failed.

All 23 later rosters remained cached. None had authority and none of the old preparations remained current. The replacement resumed at epoch 285 from height 2,016. Preparing days 8 through 30 again took 141,057,022 gas and 838,940 bytes. The first pass took 193,975,969 gas and 905,180 bytes. The comparison includes a different starting checkpoint and storage state. The uninterrupted marker run used 258,732,462 gas to reach the same final root.

**Day 365.** No intermediate publication occurred. Caller two resumed at epoch 6,585 and spent 1,550,207,555 gas on 183 preparations and one publication. The successful inputs, gas and final checkpoint matched the [uninterrupted year run](../long_link/year.json). The late duplicate accounts for all additional gas. A fresh retry after either run detected the current checkpoint and sent nothing.

| Days | Split archive load | Packed load | Replacement launch to first receipt | Interruption to first receipt | Replacement wall time |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 30 | 8.462 s | 0.327 s | 0.886 s | 1.645 s | 6.473 s |
| 365 | 8.834 s | 0.366 s | 1.613 s | 1.928 s | 32.290 s |

Times are single observations. Wall times include process startup. The operating system can cache files. Both interruptions include a 250 ms quiet interval. The 30-day interruption also includes the 0.457 s check with no sources. The replacement ran through the 0.938 s competing publication. These measurements exclude archive distribution, network latency and settlement time.

## Reproduce privately

Use the same offline Python and Foundry environment as [long_link](../long_link/README.md). Supply its preselected `START`, independent split `YEAR` and previous output directory `ORIGINAL` with the marker build. For `PACKED`, supply the corresponding closed native year export with `blocks.bin`, `tip.json`, `rows`, `openings` and `leaves.bin`. Choose a new local `WORK` directory outside the checkout.

```sh
python -B -m unittest -v research.resume_operator.test_operator
python -B -m research.resume_operator "$WORK" --start "$START" --original "$ORIGINAL" --year "$YEAR" --packed "$PACKED" --days 30 365
```

The [source reader](source.py) checks the same pinned digest of all 105,432 length-prefixed blocks in either representation. It checks the roster, record and leaf digests and validates selected rows as they are used. Failover occurs at archive selection. Loss of a later opening stops the run. The scheduler has no alternate trust root and no option for an external provider, wallet or live chain.

Read `WORK/run-30.json` and `WORK/run-365.json` for the per-caller reports, transaction hashes, receipt digests and timings. The [summary](evidence.py) checks a contiguous sequence of mined receipts, compares the original input hashes and writes `WORK/results.json`. Compare receipt and input digests separately from machine-dependent timings.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
