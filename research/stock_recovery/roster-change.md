# Measure the removal of an inactive voter

The stock6529z rehearsal uses a separately pinned synthetic network. It tests whether a relay can prepare the next roster under the old one and then publish a checkpoint supported by a smaller set. All the [ordinary receipt checks](README.md) apply. The [measurements](results-z.json) have separate tip, bootstrap, deployed runtime and receipt hashes. The original stock6529y measurements remain in [results.json](results.json).

## Reproduce

Build the [stock link](../stock_link/README.md) with `--profile z` and set `OUT` to that build's `work/foundry-out`. Set `PUBLIC` to the sealed stock6529z export. Choose two fresh directories `WORK` and `CONTROL` outside the checkout and the inputs. The second run reads the first. Use the independently pinned SHA-256 of the tip at slot 37,512.

```sh
python -B -m research.stock_recovery "$WORK" --profile z --public "$PUBLIC" --artifacts "$OUT" --days 13 --tip 37512 671481eba5dcf2446d439a1611e0320eb8e00cbd1d5d1d5da28ee6ba2f2de46a
python -B -m research.stock_recovery.audit "$WORK/check.json" "$WORK" --profile z --compare research/stock_recovery/results-z.json
python -B -m research.stock_recovery.turnover "$CONTROL" --reference "$WORK" --public "$PUBLIC" --artifacts "$OUT" --tip-sha256 671481eba5dcf2446d439a1611e0320eb8e00cbd1d5d1d5da28ee6ba2f2de46a
```

Compare `CONTROL/turnover.json` with the [reference refusals](turnover.json). Each run stores raw transaction data and the corresponding `run.json`. The turnover test needs the day 13 run. For the ordinary checks, the other durations use the corresponding rows' `days`, `slot` and `tipSha256`. Using the Y profile with a Z tip or the reverse fails before delivery.

## Actual Prague costs

These figures exclude the 11,879,138 gas and 55,951 input bytes for deployment. The publication counts toward the total. The last column covers the extra cost of replaying every successful call once.

| Days | Height | Slot | Calls | Total gas | Bytes | Publication gas | Duplicate gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 16 | 16 | 1 | 6,020,282 | 35,236 | 6,020,282 | 1,014,220 |
| 5 | 14,400 | 14,400 | 6 | 42,694,837 | 264,120 | 10,799,313 | 8,089,470 |
| 13 | 37,438 | 37,440 | 14 | 97,510,707 | 624,536 | 6,248,928 | 19,302,710 |
| 19 | 54,718 | 54,720 | 20 | 135,128,325 | 877,616 | 6,261,934 | 27,312,110 |

The 13-day recovery cost 5,041,237 more gas than the Y run over the same interval. The histories have different signed blocks, votes and openings. Z needed two 17-frame handovers instead of one. The difference cannot be attributed to the roster change alone.

At 19 days the full Z run cost 4,679,062 more gas. The final seven deliveries, from day 13 through publication, cost 43,866,546 gas and 295,164 bytes on Z. They cost 44,073,438 gas and 297,916 bytes on Y. These sums cover successful transactions 29, 31, 33, 35, 37, 39 and 41 in each 19-day `run.json`. Both runs retained five active units under rule 18. Only Z removed the sixth key.

## Actual skipped slots

The day 5 publication covers slots 14,416 and 14,440 with no blocks. The selected checkpoint at epoch 1,800 was first realized at slot 14,424 and height 14,423. Four active votes at slot 14,432 were insufficient. The fifth counted at the next transition. That epoch's first produced block was at slot 14,441 and height 14,439. The 17 signed frames include one missed slot between the first and last frame. The earlier skip was between the selected checkpoint and the target's parent. Elapsed time to the selected checkpoint was 432,000,000 milliseconds. The verifier published no intermediate checkpoint.

## The membership change

At day 12 the roster still contained six keys with five active units. The old roster endorsed the selected handover at epoch 4,650. Its successor contained the five active keys. The retired key occupied the last position, so the five survivors kept their indices. The three overlapping proposer windows all had mask 31. The endorsed target carried participant mask 15 and weight four. The [membership reader](../stock_windows/membership.py) checked the cross-day participation openings. The publication input matched its exact ABI proof hash.

A fresh verifier repeated the 14 successful calls and interleaved two wrong-day deliveries. The premature five-key list cost 1,333,460 gas on day 12. The stale six-key list cost 1,316,790 on day 13. Both previews returned `WrongRoster()`. Both transactions reverted without logs or changes to the verifier's storage root. Each correct delivery then used the same bytes and gas, emitted the same events and produced the same state as the uninterrupted run. This test exercises a last-position removal. It does not cover a surviving key changing index.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
