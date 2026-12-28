# Checkpoint delivery with 30-second slots

The faster clock can support more frequent checkpoints. It cannot by itself make them cheap to publish. For example, the provisional hourly case costs operators **350.93 ETH per year** at 5 gwei if every success comes with one included losing transaction. At 10 gwei it costs 700.11 ETH, well above the example sponsor payments of 353.685 ETH.

These figures apply the 30-second clock to **gas measurements from a different, 300-second schedule**. They are sensitivity tests. The [offline model](../../tools/r19/stock_cost.py) can replace the direct gas and build times with local 30-second receipts. It neither selects a live fee nor enables a reward.

## Eligible checkpoints

The local [ClockLink trial](../../test/r19/compact/ClockLink.sol) uses eight 30-second slots per epoch and 360 epochs per day. The next roster can first appear at 22:00 UTC, epoch index 330. The selected checkpoint and the epoch two steps later need the same authority day. This leaves indices 0 through 357 on a regular day. To continue, the verifier needs a supported checkpoint from indices 330 through 357 that authenticates the next roster. The terminal evidence at index 357 includes the first block of the next day and can load that list. This works only when the next day is inside the trial. On the final day that block would be at slot 51,840, which the bounded verifier rejects.

We measure the requested intervals from the last eligible checkpoint of the previous day. Round each due time forward to a checkpoint. The 15-minute schedule has gaps up to 16 minutes and up to three minutes of rounding. The 30-minute schedule has gaps up to 32 minutes and up to two minutes of rounding. The longer intervals divide evenly. All five schedules include index 357 and assume uninterrupted access to evidence. Other phases can require an extra roster update.

Native finality takes 480 seconds on this regular path. The compact proof needs another 240 seconds of native evidence. Assume one second to assemble it from existing material, 12 seconds for transport and 48 seconds for inclusion. The checkpoint is then 781 seconds old. Add the [120 historical Sepolia delays](settlement-window.md) from block timestamp to the common finality poll, then allow 60 seconds to act. Only **52 of 120** fit a 30-minute lifetime. The 95th percentile is 2,006.288 seconds rounded up to the next millisecond. The polls are correlated and come from another trial. A local receipt confirms neither public inclusion time nor Ethereum finality. Applications set their own age limits.

## Provisional annual comparison

Amounts are ETH over 365 days. The [earlier six-key measurements](state-costs.md) provide 6,654,054 gas per direct routine update and 8,210,097 gas per daily roster update. Each day includes one roster update in place of one routine update. The direct column covers gas only.

| Interval | Calls | Direct at 5 gwei | One operator at 5 gwei | Two racing at 1 gwei | Two racing at 5 gwei | Two racing at 10 gwei | Sponsor credits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 min | 35,040 | 1,168.63 | 1,195.77 | 284.55 | 1,394.70 | 2,782.40 | 1,404.885 |
| 30 min | 17,520 | 585.73 | 599.31 | 142.57 | 698.86 | 1,394.21 | 704.085 |
| 1 hour | 8,760 | 294.29 | 301.07 | 71.59 | 350.93 | 700.11 | 353.685 |
| 4 hours | 2,190 | 75.70 | 77.40 | 18.35 | 89.99 | 179.54 | 90.885 |
| 24 hours | 365 | 14.98 | 15.27 | 3.56 | 17.51 | 34.94 | 17.885 |

The paid path adds the earlier measured wrapper overhead of 84,454 gas for routine calls and 85,444 for roster calls. Each win includes one 50,460-gas withdrawal. With competition the loser spends 1,114,480 or 1,206,650 gas and gets no credit. We charge each attempt 0.0001 ETH in preparation and no separate compute fee by default. A separate compute rate prices the build time once per attempt. Exclude that work from preparation when supplying both rates.

The sponsor example offers a flat 0.040 ETH per routine update and 0.049 ETH per roster load. These hypothetical offers assume sufficient funding and willing operators. Payments transfer money from sponsor to operator. Adding the two columns would count this transfer twice. The program reports deficits by job even when the yearly total is positive. Operators can decline work, and paying one winner cannot guarantee a second supplier.

### Setup, reads and recovery

* A separate setup example deploys the helper and verifier at a pinned earlier checkpoint for 11,179,282 gas. First synchronization takes another 8,072,057 gas. At 5 gwei those together cost about 0.09626 ETH. A sponsor deposit adds 47,265 gas in the earlier experiment. Reward contract deployment, subsequent funding and withdrawals by sponsors are outside these totals.
* Standalone transactions for wallet and consolidated TDH, NIC and an aggregate REP vector took 107,779, 73,401 and 71,808 gas respectively. The model gives per-call costs and separate annual totals for one such transaction per update. Local view calls pay no transaction fee.
* From a previously loaded roster, one direct link per elapsed day projects to 8,210,097 gas for a day, 246,302,910 for 30 days and 2,996,685,405 for a year. At 5 gwei, including preparation once per link, the respective costs are 0.04115, 1.23451 and 15.01993 ETH. These are separate catch-up transactions. The verifier has an 18-day schedule. Larger cases repeat the cost structure beyond that schedule. A missing authorization can prevent recovery at any price.

## Repeat and replace the inputs

Run the checks and defaults from the bridge root with Python 3.10 or later. All calculations use integer wei. Rates are effective prices including any tip.

```sh
python -B -m unittest tools.r19.stock_cost_test
python -B -m tools.r19.stock_cost --price-wei 5000000000
python -B -m tools.r19.stock_cost --losses 2 --generation-ms 2500 --compute-wei-per-hour 1000000000000000
```

For measured gas use a report from [compact_cost](../../tools/r19/compact_cost.py) made with `--slot-ms 30000`. The optional [walk](../../tools/r19/compact_walk.py) must use that same clock and the complete `--output` report in all mode. The walk describes available offline inputs. No read of the receipt report or walk independently verifies consensus.

```sh
python -B -m tools.r19.stock_cost --receipts "$RECEIPTS" --walk "$WALK"
```

The program separates deployment and the first advance from subsequent calls. It groups single links by whether the builder had to load a previously unseen roster, including the terminal signature's day. Authorizing a later list alone does not load it. It reports multi-link calls separately. Each observed group uses its mean gas, bytes and local build time rounded up. Any missing group retains a labelled proxy. The measured build timer covers assembly from exported material and encoding. It excludes generating or retrieving the archive.

The paid wrapper, withdrawal, deposit and claim figures remain proxies. For a duplicate the model uses the larger of the previous losing receipt and the observed direct call's Prague calldata floor. An included losing transaction can cost more. The walk reports gaps and unavailable authority transitions separately. The annual model still assumes a complete, regular history with no delays beyond the specified inputs.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
