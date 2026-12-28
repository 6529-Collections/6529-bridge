# V33 direct handovers with seven signed frames

This local experiment prices the sealed 256-seat V33 reuse case under the conditional Amsterdam interpreter. It reproduces 14 deployments, the initial table, 21 daily roster transitions and one public checkpoint from genesis to slot 6064. Native votes target slot 6080. The supporting branch ends at slot 6086.

## Result

Each of the 22 accepted links needed six credited groups. The last link reached 23,711,400 weight after five groups and 28,632,880 after six, against a denominator of 37,923,840. The realized checkpoint at slot 6064 was `0x053f748aca1af1542b131c10a4c1ced2530b75d37bc0b650468d6c21b2c2c7f6`. The V33 observation for the shorter support window was `0x207b79210189c079526331af9bf655ca47e5c63cce6e1d3564f75bb6ebc55329`.

| Phase | Calls | Input bytes | Prague gas | Amsterdam before refund | Amsterdam charged |
| --- | ---: | ---: | ---: | ---: | ---: |
| Deployment | 14 | 109,014 | 23,827,253 | 165,110,617 | 165,110,617 |
| Initial table setup | 10 | 69,160 | 15,475,997 | 73,578,727 | 73,578,727 |
| Handovers and table updates | 42 | 799,592 | 215,521,424 | 237,872,404 | 237,872,404 |
| Final publication | 1 | 36,484 | 9,690,569 | 10,525,109 | 10,525,109 |
| Accepted total | 67 | 1,014,250 | 264,515,243 | 487,086,857 | 487,086,857 |
| Additional refusals | 13 | 266,036 | 34,378,341 | 32,373,313 | 39,600,406 |

The largest charge was 15,703,644 for the Sign constructor, leaving 296,356 gas. The successful calls after setup used 248,397,513 gas in total. Their peak was the final publication at destination block 101, leaving 5,474,891 gas. All refusals left contract state unchanged. The calldata floor added 7,227,093 gas to the refusals.

## Evidence

[Input and execution checks](meter.py) bind the three SHA-256 values below, the 14 initcode and runtime hashes, exact genesis and deployment arguments, callers, nonces, timestamps, all 22 empty clock blocks and each packet. The summary lists the maximum frame stop as 8. The actual evidence envelope in each handover and publication contains exactly seven signed frames, starts at 0 and stops at 7 with an empty memo. There is no preparatory call.

[The branch checker](evidence.py) opens the parent shuffle seed and reads the native finality records at the target and the last supplied frame. It checks the grouped vote source, target and parent at each credited slot. It counts each of the 192 credited identities once. The first signed frame carries votes from the preceding epoch. The six subsequent frames establish the current weight. For each selected root, five groups must fall short of the strict threshold and six must exceed it. The checker also verifies all 22 successor proofs, the independent 583-byte genesis ancestry path, staged identity bytes, daily weight tables, next-day authorization, public events and accepted return bytes.

[The audit](audit.py) checks the raw interpreter results and Prague receipts, including the 13 refusal selectors, absence of contract writes on refusal, pre-refund costs and calldata floors. The alternate caller repeats the successful final publication from its pre-call state 300 seconds later. That preview is discarded and excluded from all costs. The following duplicate is an actual modeled refusal.

The model uses the pinned EELS revision `16898000911c1e3caa57be08509536c10ae92d3e`, synthetic actors, zero value, no sender recovery and chain 31337. The block limit is 30,000,000 gas. Individual calls must fit 16,000,000 gas before refund and after settlement, and at most 125,000 input bytes. No larger limit is tried after failure. This is conditional pricing of a specific signed history with an existing verifier. It makes no claim about live availability, future fork rules or the timing of other rosters.

## Reproduction

Use the lab checkout and the verified hidden launcher with one low-priority CPU. Set `R20_REVIEW_ROOT` to the local review archive containing the `direct30` directory. Set `R20_LAB_ROOT` to the lab directory containing the pinned fork model. Keep child-only temporary files under the review volume. The primary output is `meter33-first` under the review root. The optional `R20_EARLY_FALLBACK` names a separate local scratch directory when the primary volume lacks the reserved space.

Run the meter once with fresh result paths. Use the independently retained output SHA-256 as `$Digest`. To review an existing run, use only the second command with a new comparison filename.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_early_meter.meter
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_early_meter.audit $Digest comparison.json
```

| File | SHA-256 |
| --- | --- |
| s33/build.json | `c9f45e80eb0b2e892f415352d4d7e87583da28c473d0fbdbf6e3e40cc153e112` |
| trial33/summary.json | `b070cf09209cad311f4ba1c8a4ca3f061bf7a1dd3b05afe043c5b0c5e75d719a` |
| trial33/reuse/run.json | `f89d421582cec3d8f42e8c9fa61a4cec17d384721f77598ff4e361da1b361690` |
| meter33-first/result.json | `69905f34ae2d6aeaef5964dcd81d482b006abd50feb2b3cffeeb339c231867b7` |
| meter33-first/comparison.json | `d75ee90ebc2ae36fbabd705582454448e88305c72ac923518c363239366d9770` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
