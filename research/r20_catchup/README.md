# One application update across 21 native handovers

**The app can jump straight from genesis to slot 6064. The verifier still processes each change of authority.** On the signed 256-member test history, the last transaction cost 10,826,211 gas on local Prague when the 21 handovers were ready. Splitting that last step let another caller finish it. The two calls together cost 11,636,420 gas.

Later tests cover [reusing work after a competing publication](carry.md) and [ending the proof as soon as the votes suffice](early.md). A [relay handoff](../r20_frames/README.md) also tests resending only the work that remains. The measurements below retain the earlier controller for comparison.

## What Ethereum verified

The [input reader](../r20_large_input/README.md) pinned the genesis files, activation, 20 rule entries, 6,096 signed blocks, 759 finalization observations and 22 lists. This is the synthetic 256f BLS network. It has 300-second slots, eight slots per epoch, no skipped headers, 32 scheduled voters per slot and no membership changes. All 256 weights changed at both post-activation crossings. The [V29 profile](../r20_large/README.md) and the independent old-day evidence requirement still apply.

The [publication code](Publish.sol.inc) separates two views of the chain.

* `frontier()` reports the last checkpoint verified for consensus. A handover can change the eligible roster only after the existing validators authenticate the checkpoint, its successor roster and their own support through the final slot of the day. The contract emits `Handover` and keeps the application archive unchanged. These transactions, their data and the current frontier remain visible on Ethereum.
* `latest()`, `lastHeight()` and `observation(root)` describe the application archive. A jump checks both the ordinary link from the last frontier and a direct history opening from the published checkpoint. The 583-byte path from genesis proves ancestry under the selected state's transaction history accumulator. That path alone cannot prove finality.
* An independent caller can use `publishFix` to publish an already verified frontier with the matching state fields and ancestry. A consumer still chooses its own age bound. If no later state is available, the application can refuse a valid historical fix on age grounds.

The final selection E6064 was recorded as finalized at T6080. Votes on that executed target through 6087 contributed 33,228,360 of 37,923,840 weight. Only E6064 became a new application root on the single-jump path. State claims must open against that root. A weight proof, a relay or a prepared fragment has no independent authority.

These checks rely on the pinned anchor and enough honest native voters validating the executed target. They do not execute arbitrary earlier transactions. There is no general rule for recovery across an expired or disputed trust anchor. The native client must provide the authorizing old-day history. If that evidence is unavailable or late, the bridge must stop.

## What it cost

The table counts successful Prague calls from initial deployment, including the first list. Full installation recomputes the native list commitment. Reuse opens the finalized pair and weight commitment instead at the final two changes. Before those changes all callers use the complete list path.

| Version and route | Calls | Gas | Input bytes | Final step gas |
|---|---:|---:|---:|---:|
| V30 reuse, one call per link | 67 | 288,286,268 | 1,065,694 | 10,803,460 |
| V30 reuse, two calls per link | 89 | 305,979,220 | 1,966,550 | 11,612,634 |
| V31 full, one call per link | 67 | 290,571,430 | 1,063,982 | 10,808,593 |
| V31 reuse, one call per link | 67 | 289,579,868 | 1,068,462 | 10,826,211 |
| V31 full, two calls per link | 89 | 308,282,808 | 1,964,838 | 11,616,802 |
| V31 reuse, two calls per link | 89 | 307,295,246 | 1,969,318 | 11,636,420 |

V31 split reuse used 39,152,077 gas for setup and 256,506,749 for the 21 handovers. The largest successful call used 6,167,402 gas. Thirteen additional refusal probes cost 22,024,044 gas. A late sender replaying the winning call earned nothing. No transaction transferred funds. The two final calls used 80,296 input bytes.

On Prague both versions passed eight paired runs. The [comparison](compare.py) checked 728 receipts per version including refusals, with identical calldata, submitters and outcomes after deployment. The version numbers give the accepted observations different digests. All 22 selected block roots, support roots and tallies matched the corresponding V29 results. Skipping the extra application update at 5776 changes the ancestry opening at 6024. The check rebuilds the two paths separately.

### Why the module layout matters

The original V30 controller exceeded 16 million gas at deployment under the conditional Amsterdam interpreter. Storing its code and initial state alone required 18,742,500 gas. [V31](modules.py) moves the publication logic to the pinned Registry and the pure history check to Tables. It retains 14 deployments and the same storage layout across all modules that access controller state. Its controller runtime shrank from 9,634 to 4,825 bytes. All 14 creations then fit the same limit. The largest was Sign at 15,674,281 gas. This is an offline pricing comparison.

### After twenty days without an update

[Recovery](recovery.py) starts from an application checkpoint at slot 264. In the cold case it sends no more transactions until slot 6087 is available. In the prepared case it performs the handovers as their evidence arrives. It checks identical calldata, event hashes, gas and state on both paths. Each transaction occupies one simulated 12-second destination block. The cost after A excludes initial deployment, the prior checkpoint and the negative control transactions.

| V31 case | Calls after A | Total gas after A | Calls after support | Delay after support |
|---|---:|---:|---:|---:|
| Cold, one call per link | 42 | 240,185,759 | 42 | 504 s |
| Prepared, one call per link | 42 | 240,185,759 | 1 | 12 s |
| Cold, two calls per link | 63 | 257,171,213 | 63 | 756 s |
| Prepared, two calls per link | 63 | 257,171,213 | 2 | 24 s |

The last checkpoint was already 6,900 seconds old at support on this test clock. The model excludes proof creation, transport, competition, Ethereum finality and readback. The 20-day interval tests continuity under an assumed valid historical anchor. It supplies no public-network anchor renewal policy.

### A competing publication

A separate V31 run exercised 105 calls. With 264 published and 6024 verified, the first relay prepared half the final step. A second relay published 6024 for 167,437 gas. The previous preparation tag still existed, but its public anchor had changed. The contract refused both old routes, required another preparation costing 6,157,006 gas and then allowed a normal update to 6064. All 14 expected refusals reverted. The contest checks the controller storage root before and after each refused publication. This race matters when deciding how to reimburse work.

## Reproduction

Use the hidden runner and offline environment of the [V29 lab](../r20_large/README.md). Supply the closed archive `$A256`, its V29 generated build `$Base`, the [independent reference](../r20_large_input/README.md) `$Oracle` and its SHA-256 `$Digest`. Select a fresh external directory `$W`. Run each command with output captured in a local log outside the checkout.

```powershell
$py = '../.venv/Scripts/python.exe'
python ../run.py $py -B -m research.r20_catchup.build $Base "$W/build" 256 --version 31
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/split" 256 --version 31
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/direct" 256 --version 31 --stops 8
python ../run.py $py -B -m research.r20_catchup.run $A256 "$W/build" "$W/race" 256 --version 31 --mode race
python ../run.py $py -B -m research.r20_catchup.compare $A256 $Oracle $Digest "$W/build" 31 256 "$W/split=$Split" "$W/direct=$Direct" "$W/race=$Race"
python ../run.py $py -B -m research.r20_catchup.recovery "$W/split/seed" $Seed "$W/build" "$W/outage" 256
```

Supply the verified summary digests as `$Split`, `$Direct` and `$Race`. Use the seed case's run digest from the corresponding summary as `$Seed`. Repeat recovery with the direct input, matching digest and a new output path. For V30 use version 30, omit the race and keep separate output paths. Build digests are in [compiled.json](compiled.json) and [modules.json](modules.json). The 1,024-member builds here cover pre-vote inputs only.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
