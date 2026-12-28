# Hand off the remaining frames

After the first relay left, another caller finished the update in 15,780 input bytes for 3,913,049 gas on local Prague. Sending the full evidence again on [V33](../r20_catchup/early.md) took 38,820 bytes and 4,277,808 gas. The first preparation cost 22,833 gas more on V34. The gain comes from sending less data on the second call.

## What a relay can rely on

The [controller](compact.py) still requires a complete link from the first relay. That includes the two selected points, ancestry, prior state openings, target, all seven signed frames in this example and a terminal opening. It checks the initial state, validates the frame range and next roster fields, executes the requested prefix and emits the resulting intermediate state. The publication remains unchanged.

The contract binds the deployment, source bootstrap, version, verified frontier and support slot, day, authorized list, ordered weights and digest of the entire original link. At each stop it also commits to the actual work state and the remainder. The latter covers both points, the terminal opening and all remaining frame hashes in order. A replacement caller uses the [projection](wire.py) with existing ABI types.

| Field | At position zero | At a later position |
| --- | --- | --- |
| Selected point and parent | Both, in full | Both, unchanged |
| Ancestry | Native path | Keccak digest of the original ABI-encoded array of one link |
| Current and successor lists | Empty, previously authenticated | Empty |
| Openings | Nine or thirteen | Original opening at index eight only |
| Signed frames | All | From the absolute start position through the end |
| Intermediate state | Empty | Exact bytes from the previous preparation event |

Every call supplies the ordered weight bytes. All stop values are absolute exclusive positions. The controller authenticates the projection against the recorded tag before processing it. It recomputes the next tag after a partial step. A digest supplied by a caller cannot substitute for this lookup. The last step still checks the native threshold and the terminal finality opening. The publication path must also prove ancestry from the current application checkpoint.

## Evidence and cost

The input is the closed 256-seat synthetic BLS history from [V33](../r20_early_input/README.md). All 21 native handovers remain mandatory. Only the final state at slot 6064 becomes visible in the examples below. The archived support ends at 6086. Each row covers the same initialization and uses the ordered identity cache when the native permission allows.

| Calls per link | Successful calls | Gas with setup | Input bytes | Largest call in gas | Last link gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 67 | 264,755,203 | 1,015,182 | 9,692,317 | 9,692,317 |
| 2 | 89 | 274,122,008 | 1,362,630 | 6,142,635 | 10,119,496 |
| 4 | 133 | 293,262,568 | 2,210,998 | 2,911,124 | 10,990,200 |

One call is cheapest here. A split reduces the maximum gas required for a single transaction and allows a new sender to continue. The two-call run consumed 52,264 bytes for the last link, including the public history path. The numbers exclude refusal tests, payment and destination finality.

In the competing publication case the app advanced from 264 to 6024 while the vote calculation was partly done. The previous publication path expired. The already verified consensus frontier stayed at 6024. Reusing the preparation let the second relay publish 6064 with an ordinary advance. The verifier refused a repeated preparation, changed digest, altered points, different opening, missing, changed, additional and reordered frames, wrong state or weights, a stale publication and duplicate delivery. See the [controls](controls.py).

## Reproduction

Use the [previous lab setup](../r20_catchup/early.md#bounds-and-reproduction), the same signed archive, the independently checked V33 input record, a fresh external directory and the [V34 build hashes](../r20_catchup/frames.json). The comparison rechecks the V33 observations, then derives V34 commitments over exactly those states. Supply each summary SHA-256 as an independent input.

```powershell
python ../run.py $py -B -m research.r20_catchup.build $Base "$W/build" 256 --version 34
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/split" 256 --version 34
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/four" 256 --version 34 --mode reuse --stops 1 3 5 8
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/direct" 256 --version 34 --mode reuse --stops 8
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/race" 256 --version 34 --mode race
python ../run.py $py -B -m research.r20_catchup.compare $A256 $Oracle $Digest "$W/build" 34 256 "$W/split=$Split" "$W/direct=$Direct" "$W/four=$Four" "$W/race=$Race"
```

The last 8 in the requested schedule selects the end of the available window. The final stop sent here is 7. The separate 1,024-seat build tests compilation against an independently pinned bootstrap. It has no bearing on the signed 256-seat measurements.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
