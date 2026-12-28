# Choose the checkpoint at the end of a long recovery

An application can get fresher data while another caller finishes preparing voting authority. In this synthetic year on a local Prague chain the last sender published a checkpoint 24 minutes newer than the first eligible one. All 365 earlier calls matched the [original recovery](../stock_recovery/README.md) in input bytes and gas. The public checkpoint stayed at genesis until the single publication.

## What each reader knew

The [driver](replay.py) launches five separate [reader processes](producer.py) in sequence. Each starts from a separately pinned prefix of the signed Y archive, the public source directory and the current destination record. That record identifies the last authorized day, its roster and the checkpoint that authorized it. The new process receives no other reader's index, queued bytes, cursor or operator secrets.

The driver finds the last consecutive day in contract storage. Each reader scans its own closed prefix, checks the earlier tips, reconstructs the authorization route and verifies the starting record. Only then does it build the next inputs. This tests restarts at transaction boundaries. It does not simulate an unconfirmed transaction during a crash.

| Native slot available | Days already prepared | Further calls | Most recent supported epoch |
| ---: | ---: | ---: | ---: |
| 1,051,120 | 0 | 183 | No candidate for the new day |
| 1,051,200 | 183 | 50 | No candidate for the new day |
| 1,051,224 | 233 | 50 | 131,400 |
| 1,051,248 | 283 | 50 | 131,403 |
| 1,051,272 | 333 | 32 | 131,406 |

At each of the last three cuts the most recent native finalized epoch was one higher. The bridge still needed its supporting votes. For the selected epoch 131,406 the actual block was at slot 1,051,248, finality was visible at 1,051,264 and support ended at 1,051,272. The contract verified the signed evidence and the paths back to the original checkpoint and to the authorization for the applicable day.

## What happened on the destination

Two local addresses alternated between preparation periods. A call preview with missing authority refused each of the three proposals. After preparation all three previews succeeded from the same genesis state. The caller chose the newest of those results. The older two submissions and a replay of the winner then reverted without changing the resulting storage. Each refusal consumed gas.

| Calls | Number | Gas | Input bytes |
| --- | ---: | ---: | ---: |
| Deployment | 2 | 11,879,126 | 55,951 |
| Daily preparations | 365 | 2,307,252,222 | 15,626,036 |
| One publication | 1 | 6,286,065 | 42,756 |
| Rejected submissions | 3 | 3,983,830 | 128,236 |

The [independent receipt check](audit.py) compares the mined preparation inputs with the earlier route. It checks the origin links, timestamps, ordered logs, candidate bytes, support frames and final root. The EVM checks the signatures. The [tests](test_refresh.py) pin the digest of all 371 receipts.

## How much time the application gained

These are local clock scenarios. The 30-second source slots and signed observations come from the archive. The lab starts preparing at 23:20 on day 365 of the history, forty minutes before the year boundary. Each fresh read has a 120-second allowance. A separate transaction lands every 12 seconds during each delivery sequence. The first sequence finishes 84 seconds before midnight. The last publication lands at 00:44:36.

The observation column adds the [one measured Sepolia delay](../../docs/r19/native-status.md#timing-and-finality) of 1,049.743 seconds from block timestamp to the first matching finalized execution hash. Actual inclusion and finality vary. The full historical storage checks took longer. No public transaction occurred in this test.

| Selected epoch | Age at inclusion | Age at modeled observation | Age limits met at observation |
| ---: | ---: | ---: | --- |
| 131,400 | 44m 36s | 62m 5.743s | 120 minutes |
| 131,403 | 32m 36s | 50m 5.743s | 60 and 120 minutes |
| 131,406 | 20m 36s | 38m 5.743s | 45, 60 and 120 minutes |

None met the 30-minute limit. A same-day TDH application also needs a current daily record. Selecting a newer checkpoint cannot change the day of the record within it. A sponsor who names one exact checkpoint must authorize a new offer or a separately specified range before a different publication can earn its bounty.

## Reproduce

Use the pinned [stock verifier](../stock_link/README.md) and the signed synthetic Y inputs through slot 1,051,272. Set `PUBLIC` to the closed public export, `OUT` to the matching `work/foundry-out` artifacts, `REFRESH_BASE` to the original 365-day report directory and `REFRESH_WORK` to a fresh directory outside all inputs. Export both `REFRESH_` variables for the optional full audit test. Use the checkout root, the [Python environment](../../requirements-ci.lock), Foundry 1.7.1 and a noninteractive runner.

```sh
python -B -m research.stock_refresh "$PUBLIC" "$OUT" "$REFRESH_BASE" "$REFRESH_WORK"
python -B -m research.stock_refresh.audit "$REFRESH_WORK" "$REFRESH_BASE"
python -B -m unittest -v research.stock_refresh.test_refresh
```

This reproduces a specific schedule with synthetic balances, a retained six-member roster and all signed inputs available. It assumes an existing trusted genesis. A new deployment needs its own recent trust anchor. These measurements give no guarantee of future voter availability. All calls use zero value, a disposable node and chain ID 31337.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
