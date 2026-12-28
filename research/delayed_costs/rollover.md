# The first delayed roster change

The local verifier accepted a prepared roster and used it the next day. An update shortly before the first preparation reduces the reward available for that preparation. At 5 gwei, even the highest offer before expiry falls short in the measured sequence. A second measured path solves the cost problem but leaves less time to retry.

## Reproduce

Use the three reference inputs defined in the [closed sample instructions](README.md). Keep both sealed reports and the selected evidence files alongside the records. The CLI checks the two report hashes, history, pin, receipt totals, records, roster commitments and event timeline. It relies on the original native verification and receipt checks.

```powershell
$prefix = '../finality/stock-path/prefix-2928'
$observed = '../finality/stock-path/observed-2928'
$roll = @(
  '--timeline', "$observed/timeline.jsonl",
  '--timeline-sha256', '309c1c635aac98159b25e3aed5d0a8321822b163c7da544e38f227cca128be71',
  '--snapshot-records', "$prefix/evidence/records.jsonl",
  '--snapshot-records-sha256', 'b91295e70fa8d5a69dc174c007d8473b55e38e7ebb756d8e429b5b0aa8479795',
  '--through-slot', '2928',
  '--first-rollover', "$prefix/verified.json", "$observed/verified.json",
  '--routes', '../finality/stock-path'
)
python ../run.py ../.venv/Scripts/python.exe -B -m research.delayed_costs @inputs @roll
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.delayed_costs.test_model research.delayed_costs.test_rollover
```

Use the JSON `rollover` and `routes` sections for these results. The top-level section includes replay from genesis. The four pinned `routes-*.json` reports come from separate local runs of `tools.r19.delayed_cost` on the same sealed prefix. Each starts at genesis and advances to 320 and 324, optionally to 328, then to the chosen preparation and 362. The offline analysis compares each update against the recorded source, duplicate receipt and TDH read.

## Startup and continuing delivery

The operator first observed slot 1,710. The first 48 accepted updates already had enough support then. The operator delivered 13 at header 1,710, 25 at 1,712 and 10 at 1,714. This took 7.728 host seconds. Epoch 209 gained support at 1,712 and shared the final catch-up batch. Removing it leaves 31 observations after the queue cleared.

| Receipt group | Calls | Gas | Input bytes | Verified application reads |
| --- | ---: | ---: | ---: | ---: |
| Existing backlog through epoch 205 | 48 | 357,761,302 | 1,912,768 | 41 |
| New support from epoch 209 through 362 | 32 | 266,245,461 | 1,405,408 | 32 |
| All local advances | 80 | 624,006,763 | 3,318,176 | 73 |
| Subset after queue cleared | 31 | 256,756,042 | 1,356,796 | 31 |

Seven backlog updates lacked an application sample. The operator separately skipped 13 missing selected boundaries, 10 unsupported finality cases and one day crossing. Those skips consumed no receipt gas. The 32 newly supported updates took 423.006 ms to assemble and 4,724.849 ms in local submit calls combined. Their application queries estimated 104,367 to 106,765 gas. They were reads.

The 31 updates after the queue cleared had a median 184 ms from capture to checked receipt, a 95th percentile of 210 ms and a maximum of 317 ms. Only epoch 354 took another slot from support to capture. Epoch 209 had two extra slots plus 2,073 ms in the last batch. A source slot carries 30 protocol seconds. The local producer ran faster, so subtracting a synthetic native timestamp from a host clock would misstate age.

## How long a checkpoint stayed useful

The local projection places capture at the observed slot and adds the measured host delay through the receipt check. The 32 newly supported updates ranged from 720.111 to 1,470.181 seconds old by this convention. The median was 1,200.193 seconds. Host spacing between receipts ranged from 46.748 to 143.869 seconds. The projection is approximate because the capture position within a slot is unknown.

The interval from slot 1,710 to 2,928 contains 36,540 protocol seconds. Only the 32 new updates count toward coverage below. Every application reserves 60 seconds. The two public timing scenarios start at the captured slot with one second of preparation, 12 seconds of transport and 48 seconds for inclusion. The final column adds another 1,000 seconds for finality. The horizon cuts off later benefits from the last checkpoint.

| Lifetime in seconds | Local projection, usable seconds | Modeled inclusion | Modeled finality |
| ---: | ---: | ---: | ---: |
| 1,530 | 6,142.826 | 4,537 | 0 |
| 1,800 | 14,512.467 | 12,568 | 0 |
| 2,700 | 34,256.284 | 33,650 | 9,289 |
| 3,600 | 36,357.717 | 36,238 | 31,911 |

At rollover the verifier retained epoch 354 until epoch 362 arrived. The two receipt checks were 93.925 host seconds apart. Their projected spacing was 1,409.919 protocol seconds, leaving the previous checkpoint 2,640.111 seconds old at replacement. With a 30-minute lifetime and 60-second action reserve that leaves 900.111 stale seconds. With a 45-minute lifetime the nominal shortfall is 111 ms, below the certainty of this projection. The oldest superseded checkpoint in the sample was epoch 226 at a projected 3,600.210 seconds when 235 arrived.

## What the sponsor buys

Epoch 331 selected slot 2,648 at height 2,320. Its native record appeared at 2,672, with support and capture at 2,688. This authorized day 20,747 for 9,520,213 gas and 49,476 input bytes. Preparation took 12.439 ms and capture through receipt took 187 ms. The old roster counted 5 of 6 active weight units. Epoch 362 used the new roster with 76,504 of 113,464 active weight units for 6,917,126 gas and 36,036 bytes.

The model uses the same hypothetical rates and payments as the [ten-update study](README.md). Each winner adds 92,512 wrapper gas and 50,460 withdrawal gas. Each attempt costs 0.0001 ETH for preparation. The ten earlier failed direct repeats matched their Prague calldata floors exactly. Here the 32 new deliveries imply another 42,787,900 gas for one floor-priced duplicate per win, or 0.2139395 ETH at 5 gwei. No repeat or reward transaction ran in this stream.

The fixed sequence assumes each previous delivery happened even when someone had to volunteer. The 32 calls offered 0.401911 ETH from the routine pool and 0.9 from users at the modeled inclusion times. Epochs 303 and 307 arrived at age 1,531 seconds, one second after the assumed reward deadline. Raising the reward amount alone cannot make those calls eligible.

| Price in gwei | Losing calls per win | Cost of 32 in ETH | Short at inclusion | Deficits in ETH |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 0 | 0.815662 | 2 | 0.052849 |
| 3 | 1 | 0.947225 | 3 | 0.061657 |
| 5 | 0 | 1.357303 | 14 | 0.165200 |
| 5 | 1 | 1.574442 | 25 | 0.314591 |

Deficits sum individual shortfalls without redistributing surpluses. After epoch 328, the offer for 331 starts at 0.033356 ETH at modeled inclusion and reaches only 0.039333 before expiry. At 3 gwei with a losing call it needs 0.033752 ETH, so waiting 18 seconds covers the cost. At 5 gwei it needs 0.048416 solo or 0.056120 with one loss. Funding the first opportunity at that price requires another 0.015060 or 0.022764 ETH respectively. These figures assume the user deposits are already available.

If operators decline work below cost, the previous timestamp changes. The model starts this scenario after a direct delivery of the backlog through epoch 205. At 5 gwei solo, it skips 328 and the resulting full offer of 0.05 ETH covers the original cost of 331. With one loss, it skips 331 too. The conservative simulation then marks 362 as lacking a recorded authorization. This is a limit of reusing one receipt sequence.

The selected state at 328 had no prepared next roster. Epochs 331, 335, 339, 346, 350 and 354 all carried the same next roster that 362 used. The [verifier](../../test/r19/compact/DelayedClock.sol) records the first matching preparation.

## Four measured ways to cross the boundary

Each run included a direct update and a failed repeat at every step. The new calls and repeats all used the same source roots and weights as the longer run. Each TDH query returned 25,663 after the repeat. The table prices only the two steps from the indicated predecessor, using both gas receipts at 5 gwei, the same estimated paid overhead, one withdrawal per winner and preparation for both competitors. The predecessor itself is already delivered. The JSON also prices all work after 324, including 328 when present.

| From | Prepare | Direct gas | Duplicate gas | Offer ETH | Preparation cost ETH | Next day cost ETH | Two steps ETH |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 324 | 331 | 9,520,195 | 1,520,850 | 0.050000 | 0.056120085 | 0.040886730 | 0.097006815 |
| 328 | 331 | 9,520,213 | 1,520,820 | 0.033356 | 0.056120025 | 0.040886730 | 0.097006755 |
| 324 | 350 | 5,228,375 | 962,060 | 0.050000 | 0.031867035 | 0.040886990 | 0.072754025 |
| 328 | 350 | 5,228,393 | 962,030 | 0.050000 | 0.031866975 | 0.040886990 | 0.072753965 |

After 324, the two offers for 331 and 362 total 0.10 ETH. The operator still lacks 0.006120085 ETH at 331. A different operator can win 362, so the first winner cannot count on that surplus. A separate reserve payable once for the first actual authorization would address this timing problem without paying for every later record carrying the same roster. The trial contains no such reserve.

Each preparation is 1,261 seconds old at its own modeled inclusion. Waiting for 350 keeps 324 in service until it is 7,501 seconds old instead of 2,941 seconds at 331. An application has to stop accepting it much earlier if its own limit requires that. With only these two steps, 331 in turn reaches 8,221 seconds before 362 replaces it, versus 3,661 for 350. The paths test roster continuity. Regular updates still matter for freshness.

Support for 331 leaves 5,760 seconds before the scheduled day boundary. Subtracting 61 seconds for delivery and 1,000 for finality leaves 4,699. At 350 the corresponding figures are 1,200 and 139. Five more observed records carry the prepared roster after 331, but only 354 does after 350. These are opportunities in this sample. The boundary measures time to be ready for the new day and imposes no universal expiry on the evidence.

## Annual sensitivity

The `annual_ordinary` table reuses the 30 newly supported calls other than 331 and 362. It omits the authorization and first new roster load to avoid counting either at a routine cadence. It also excludes startup, infrastructure, deployment and any claim transactions. It uses the support clock and the same ideal request schedule as the smaller sample.

| Minutes | Combined credits ETH | Solo cost at 5 gwei | Cost with one loss at 5 gwei |
| ---: | ---: | ---: | ---: |
| 15 | 1,269.175 | 1,487.432 | 1,725.644 |
| 30 | 817.600 | 743.716 | 862.822 |
| 60 | 408.800 | 371.858 | 431.411 |
| 240 | 102.200 | 92.965 | 107.853 |
| 1,440 | 17.033 | 15.494 | 17.975 |

The hourly annual example falls short by about 22.61 ETH with one losing call per win. A first rollover cannot establish steady roster sizes or how frequently competing operators spend gas. Keep authorization funding separate from elapsed-time subsidies, and test that each required outcome can still earn enough immediately after a voluntary update.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
