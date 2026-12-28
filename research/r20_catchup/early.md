# Stop when the native votes suffice

On this signed 256-member laboratory history, the verifier accepted an update one slot earlier on all 22 steps. The last call cost 9,690,569 gas on local Prague with cached keys, down from 10,825,693 on [V32](carry.md). This saves 10.5% on that call. The network in the test uses 300-second slots. It does not measure the delay on a public network.

## Which state gets published

The app still receives the finalized state at slot 6064. The signed checkpoint at 6080 shows that finality. Its ordinary voters supply evidence that they executed the checkpoint. The verifier checks their duties and weights under the existing authority. It accepts the earlier state only. The observed support slot forms part of the published observation.

| Last slot included | Weight credited out of 37,923,840 | Local result | Gas |
|---|---:|---|---:|
| 6085 | 23,711,400 | Refused | 8,249,505 |
| 6086 | 28,632,880 | Accepted | 9,690,569 |
| 6087 | 33,228,360 | Accepted | 10,827,297 |

These numbers use the [same signed history](../r20_early_input/README.md). With these activity flags the minimum is 25,282,561. Each branch starts at the same snapshot. Both successful branches return the same state and record distinct support slots. The contract also refuses a mismatched finality opening and invalid stop positions. A failed call leaves the archive unchanged.

## Cost from genesis

| Local Prague path with cached keys | Setup | 21 handovers | Final update | Total gas | Successful calls |
|---|---:|---:|---:|---:|---:|
| Single call per proof | 39,303,250 | 215,521,424 | 9,690,569 | 264,515,243 | 67 |
| Split each proof across two senders | 39,303,250 | 231,599,715 | 10,461,531 | 281,364,496 | 89 |

Both paths reuse the ordered keys and accounts only after comparing their digest. They check changed weights. The split path reduces the largest successful call from 9,690,569 to 6,119,770 gas and increases total input from 1,014,250 to 1,860,194 bytes. The totals exclude control transactions, proving operations outside Ethereum and any reward. Competing publication and full-list tests are separate.

## Bounds and reproduction

V33 accepts a contiguous window of two to eight blocks starting at the exact epoch boundary that records finality. It checks the terminal proof at the actual last slot. For a handover, old voters must supply sufficient support before the change takes effect. Missing evidence stops advancement. No extra signature is required. The earlier [limits on this history](README.md) still apply, including no skipped slots or member changes. A complete archive is used to check the experiment. The input reader separately demonstrates construction from a prefix ending at the first passing slot.

Use the [offline runner](README.md#reproduction) with the V29 base, the [early reference](../r20_early_input/README.md) and a fresh output directory. The runner interprets a final stop of 8 as the end of the selected window. The submitted call uses its actual length.

```powershell
python ../run.py $py -B -m research.r20_catchup.build $Base "$W/build" 256 --version 33
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/split" 256 --version 33
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/direct" 256 --version 33 --stops 8
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/race" 256 --version 33 --mode race
python ../run.py $py -B -m research.r20_catchup.compare $A256 $Oracle $Digest "$W/build" 33 256 "$W/split=$Split" "$W/direct=$Direct" "$W/race=$Race"
python ../run.py $py -B -m research.r20_catchup.edge $A256 $PinnedReuse $Oracle "$W/bounds.json"
```

The [boundary test](edge.py) pins the original local direct run and the independent reference by SHA-256. Supply the corresponding sealed folder as `$PinnedReuse`. The [build pins](early.json) include a second, 1,024-member compilation. That compilation alone says nothing about accepting signed handovers at that size.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
