# V32 handover publication race

This local fixture replays a sealed synthetic history in the conditional Amsterdam interpreter. One relay pays to check the first four supporting frames for slot 6064. The intermediary publishes the fully verified slot 6024 while the first relay's work is still in progress. A replacement relay finishes with the same packet and saved state. The public archive advances from genesis to 264, then to 6024 and finally to 6064. There are 21 roster transitions, including the first publication at slot 264.

## Result for race256

The 90 accepted transactions all fit. The largest charge was 15,703,644 gas for Sign, leaving 296,356. After setup the peak was 6,327,407 gas. Both alternate senders reproduced the accepted publication results 300 seconds later. These discarded calls are excluded from the table.

| Phase | Calls | Input bytes | Prague gas | Amsterdam before refund | Amsterdam charged |
| --- | ---: | ---: | ---: | ---: | ---: |
| Setup including 14 deployments | 24 | 177,684 | 39,197,508 | 237,933,148 | 237,933,148 |
| Roster transitions including table updates | 63 | 1,711,548 | 256,514,584 | 281,330,644 | 281,330,644 |
| Prepare 6064 | 1 | 38,308 | 6,154,687 | 6,327,407 | 6,327,407 |
| Publish 6024 | 1 | 1,220 | 167,371 | 307,791 | 307,791 |
| Advance to 6064 | 1 | 41,316 | 5,404,827 | 5,993,227 | 5,993,227 |
| Accepted total | 90 | 1,970,076 | 307,438,977 | 531,892,217 | 531,892,217 |
| Additional refusals | 17 | 334,756 | 11,129,562 | 6,084,361 | 21,931,582 |

The interpreter recorded one new nonzero storage word for every successful preparation. The last progress tag remained unchanged through publication and all subsequent calls. At destination block 121 the published slot moved from 264 to 6024. The accepted frontier remained 6024 and the last supported slot remained 6047. At block 128 both heads reached 6064 with support through 6087. Calls 123 and 128 used the same 41,248-byte evidence envelope. The stale call included a now-unneeded 583-byte ancestry path.

The 17 refused transactions left the contract state unchanged. The calldata floor added 15,847,221 gas in total. The duplicate preparation used 570,986 gas before the floor and was charged 2,466,712. The stale catch-up cost 535,559 before the floor and 2,702,232 after. All 14 deployments together cost 164,354,421. The 66 successful calls after setup cost 293,959,069.

## What is checked

* [source.py](source.py) accepts only named, independently pinned runs. It checks the source summary, compiler manifest, constructor arguments, bootstrap, module code hashes, sender identities, nonces, timestamps, 22 clock gaps, data lengths and all 107 transaction inputs for the 256-seat case. The lab limits are 30,000,000 gas per block, 16,000,000 per transaction and 125,000 input bytes.
* [meter.py](meter.py) starts with synthetic actors and empty contract state. It runs one transaction in each occupied block. The two discarded replacement previews use the same pre-call state as the actual publications but a different sender 300 seconds later. The interpreter must match every return, raw log sequence and refusal selector. A refusal must leave contract storage and code unchanged.
* [evidence.py](evidence.py) checks the roster pages and directory, account ordering, 22 daily roots, current weights, authorization from the previous selection, native continuity, schedule, progress tags and decoded publication events. It reopens each authenticated native shuffle seed and sums the first seven duty groups, comparing them to the supported tally and strict threshold.
* [race.py](race.py) verifies the 264 to 6024 history path, the obsolete 264 to 6064 path and the live 6024 to 6064 path. It checks byte identity between the payload in the rejected catch-up call and the successful advance. It also reconstructs the malformed state and path controls, exact duplicate preparation, truncated memo, changed weight byte and truncated link.
* [slots.py](slots.py) reads the compiled storage layout and direct, read-only interpreter state. It checks the stored progress tag, authority, supported slot, accepted and published roots, last public height and three observation commitments immediately before the final preparation and after each subsequent call. These are local execution records. They have no independent destination-chain finality.
* [audit.py](audit.py) rechecks all data, ordinary and discarded calls, phase totals and the pre-refund, floor and persistent state arithmetic. Its output separates preparation, publication, continuation, refusal and stage costs.

The schedule is the lab's pinned EELS revision `16898000911c1e3caa57be08509536c10ae92d3e`. Consensus verification uses the supplied sealed branch and its verifier. The experiment does not establish live availability, arbitrary timing tolerance, inclusion guarantees or Ethereum finality. The local interpreter uses chain 31337, no RPC, zero transferred value and no live fee payment or sender recovery.

## Reproduction

Set `R20_REVIEW_ROOT` to the local review directory and `R20_LAB_ROOT` to the existing lab directory containing the pinned fork model. Use the verified hidden launcher, captured output, noninteractive input and a short child-only temporary directory. Run one low-priority interpreter job. The meter requires a fresh output directory and checks the storage reserve before writing. The replay output includes the witnesses, both alternate-sender previews, selected storage snapshots and bills in the source receipt order. To check an existing replay, run only the last command, using its independently retained result SHA-256 as `$Digest` and a fresh comparison filename.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_progress_meter.meter race256
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_progress_meter.audit race256 $Digest comparison.json
```

The allowlist fixes each profile's roster size, source directory, summary, receipt set, build, controller artifact and genesis. The code derives the roster pages, weighted tables, packet boundaries, destination block numbers and storage locations from each profile. A new size requires its own independently closed profile and allowlist entry. Changing a CLI argument alone cannot substitute different source material.

| File under meter32-first/race256 | SHA-256 |
| --- | --- |
| result.json | `40a41c4a700bb24e40560b0ed396a45866e2cf3966fb8412d6f69d82b046f494` |
| comparison.json | `d9b6d0933102daea2dc1adecee2540f1eb4f1f653d94e792bcceb09f432ebccf` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
