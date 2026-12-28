# V35 proposer and eligibility comparison

[transform.py](transform.py) takes the generated V33 controller and roster sources. Call `host(text)` on R20Medium.sol and `roster(text)` on R20Roster.sol before the enclosing build assigns its version and module hashes. Both transforms are required. The mix-in leaves the wire format, bootstrap, storage, version and scope domain to that build.

## Selection rules

- Window returns the winning index after checking the signed key ID. Sign reads that same index from the same verified identity directory. The earlier code searched the directory again by ID.
- A roster slot reads its registered account-order permutation in one copy. Other slots retain native key order. Draws still use the same seed and weighted intervals. The backup excludes every key of the primary account. The early-epoch rules, eligibility threshold and backup fallback remain in the original proposer function.
- Window shares authenticated weight rows between its initial participation and lookback checks. The preceding active-weight bound uses the active flag. The proposer total uses the eligible mask and all row weights. It equals the authenticated W when every position is eligible. Source-day translation, observation matching and mask width checks precede that shortcut.
- The bounded memory loops read uint64 weights from the leading eight bytes of each nine-byte record. The existing row loader authenticates the count and digest and reserves a trailing word. The permutation buffer reserves the same padding. A draw subtracts a weight when its remaining offset is at least that weight. The sum checks its uint64 bound before conversion.

## Library tests

[edges.py](edges.py) pins the V33 inputs after line-ending normalization. It compiles the previous and candidate roster libraries together with [Pick.sol.inc](Pick.sol.inc). The fixture models previously enrolled immutable identity pages using synthetic identifiers, repeated accounts and placeholder point bytes. Both libraries must match independently constructed list roots and sums before the tests supply rows. Enrollment, BLS signatures, publication and transaction gas belong to the enclosing signed replay.

Run from the checkout root with the V33 generated lab directory in `$Lab` and a fresh external output path in `$Scratch`. Use the hidden launcher and retain output in a local log.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_pick.edges $Lab $Scratch
```

The 256, 257 and 1,024-seat fixtures passed eight tests each. They cover full and partial masks, weight boundaries, account-order and ordinary primary draws, repeated-account backup exclusion, changed rows and wrong proposers. One control gives the same backup to both versions under two conditions. An empty mask allows all keys before account exclusion. A nonempty mask containing a zero-weight key has no backup weight and both versions refuse.

Applying the mix-in to the V33 tree produced a 9,930-byte Sign and a 9,786-byte Window using the pinned Forge settings. These are module sizes before the enclosing version and hash updates. The gas figures printed by Forge include several draws and both implementations in a single test.

## Signed 256-seat replay

The [catch-up driver](../r20_catchup/run.py) uses the [V35 builds](../r20_catchup/pick.json). Each route starts with an independently pinned synthetic BLS genesis. All 21 changes of authority must pass. The contract publishes slot 6064 once. Each path below reuses the identity list at both approved version-two handovers. The totals include deployment and initial enrollment. They exclude rejected attempts.

| Calls per link | Successful calls | Total gas | Total bytes | Peak gas | Last link gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 67 | 251,935,628 | 1,015,440 | 9,015,316 | 9,015,316 |
| 2 | 89 | 261,302,433 | 1,362,888 | 5,649,292 | 9,442,495 |
| 4 | 133 | 280,440,493 | 2,211,256 | 2,745,722 | 10,313,199 |

The [independent comparison](../r20_catchup/compare.py) matched 990 receipts across ten scenarios. Seven scenarios also have [V34](../r20_frames/README.md) controls. The two versions agreed on senders, actions and dispositions for all 750 paired calls. All 652 inputs after deployment matched byte for byte. The deployment code, versioned observations and local mining timestamps can differ. The single-call route saved 12,819,575 gas overall and 677,001 on the last link. A full list in place of both approved reuses cost 252,953,820 gas overall. Refusal cases included a repeated terminal submission from a different sender.

## Signed 1,024-seat replay

On 1024g, each of the 22 checks uses 768 timely voters. The 21 daily handovers authenticate the next roster before use. Each update can span multiple calls. A second sender can finish the first sender's work without receiving authority over the state.

| Calls per link | Successful calls | Total gas | Total bytes | Peak gas | Last link gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 113 | 554,784,606 | 2,151,880 | 11,234,544 | 18,456,511 |
| 4 | 157 | 584,566,928 | 3,311,288 | 7,003,643 | 19,814,119 |
| 7 | 223 | 629,329,921 | 5,182,752 | 4,282,834 | 21,849,518 |

On the two-call route, initial setup cost 85,834,037 gas. The handovers and next lists used 450,494,058 gas. The last two calls used 11,234,544 and 7,221,967 gas across 72,136 bytes. Thirteen separate refusals used 33,630,985 gas. Fresh lists instead of reuse cost 560,229,500 gas overall. In the competing publication case, a second sender finished the prepared work for 7,147,667 gas after the bridge recorded slot 6024. Repeated submission then failed.

## Reproduce

Use the same sealed input and [support report](../r20_early_input/README.md) for every case. The driver takes the archive path, compiled build directory, fresh output path and seat count. Set `--version 35`. Select `--stops 8` or `--stops 4 8` for the full scenario sets. Select `--mode race --stops 4 8` for competing publication, or `--mode reuse --stops 1 3 5 8` for the four-part path. Pass each directory and its summary hash to the comparison. On 1024g use `--stops 4 8`, `--stops 2 4 6 8` or `--stops 1 2 3 4 5 6 8`. The measurements use local Prague execution. The clock and signed history are synthetic. No production profile or fee policy follows from these results.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
