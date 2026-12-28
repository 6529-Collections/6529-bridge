# V36 on the two signed Rule 20 histories

The 1,024-seat trial finished the last checkpoint in one transaction at 12,774,649 gas. The [earlier version](../r20_pick/README.md) used 18,456,511 gas across two transactions. Both followed the same signed history, including the two daily changes of every weight.

## Exactly which calls changed

The native vote includes a count for each committee member. [Sign](../r20_catchup/build.py) obtains the keys from the authenticated roster. At enrollment, the verifier checks each compressed key, its coordinates and subgroup membership before writing immutable pages. The controller also verifies the ordered module hashes on deployment.

The [new code](Fold.sol.inc) can add registered points directly if every positive count equals one. This applies only to the pinned controller path. For counts above one and for independent callers, the existing multi-scalar multiplication receives the original list. The final multiplication, rejection of a zero result and signature verification remain in place. The verifier still credits only the first eligible participation. Neither weight nor finality rules change.

[EIP-2537](https://eips.ethereum.org/EIPS/eip-2537) specifies the operations. G1 addition alone does not check subgroup membership. A different source of public keys would require its own validation. These trials still depend on the native BLS registration rules.

## Measurements

Every path starts from an empty local Prague chain, installs the initial list, authenticates 21 handovers and publishes slot 6064 once. Each path reuses the authorized identity list when the weights change. The table counts successful calls, including setup. Refusals are separate.

| Seats | Calls per link | Calls | Gas | Bytes | Peak gas | Last link gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 67 | 219,591,799 | 1,015,639 | 7,543,195 | 7,543,195 |
| 256 | 2 | 89 | 228,958,604 | 1,363,087 | 4,808,080 | 7,970,374 |
| 1,024 | 1 | 91 | 429,868,396 | 1,572,375 | 12,774,649 | 12,774,649 |
| 1,024 | 2 | 113 | 445,023,129 | 2,152,079 | 8,382,484 | 13,465,406 |
| 1,024 | 4 | 157 | 474,805,451 | 3,311,487 | 5,577,613 | 14,823,014 |

At 1,024 seats the single-call route spent 85,876,870 gas on setup and 331,216,877 on handovers. The last link carried 45,796 bytes. Thirteen separate rejected calls used 51,458,047 gas. When a different sender published slot 6024 during the two-call route, a replacement finished the prepared work for 5,008,622 gas. The earlier sender's repeat failed at 757,740 gas. The [independent checker](../r20_catchup/compare.py) reconciled 844 and 1,230 receipts across nine and ten schedules.

The [routine comparison](../r20_routine/README.md) starts from a published slot 5448. Publishing every four hours through slot 6024 used 152,316,181 gas in the 1,024-seat single-call trial. Splitting that same work used 160,599,096 gas. V35 used 220,492,356 gas across the same two days with the same split.

## Reproduce

Follow the [catch-up procedure](../r20_catchup/README.md) with `--version 36` and a new external path for each output. Use the [sealed histories](../r20_large_input/README.md), matching V29 templates and [prefix reports](../r20_early_input/README.md). The [build pins](../r20_catchup/unit.json) cover both sizes. Compile the full source twice so that changes in compiler inlining across the helper contracts cannot go unnoticed. Retain the matching module hashes and deployment version even if the controller code hash matches V35.

Run each size with `--stops 8`, `--stops 4 8` and `--mode race --stops 4 8`. For 1,024 seats also use `--mode reuse --stops 2 4 6 8`. For the ordinary schedules, pass `--version 36` to the routine runner. Add `--split` for the two-call form.

To compare the native operations in isolation, use the same archive and the generated lab. Set a new external output directory for each run.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_unit.check $Archive "$Build/lab" $Scratch
```

[Six tests](Test.sol.inc) passed per history. They compare 1 through 128 keys at selected lengths, a sparse subset and a different caller. The cases with counts 2, 3 and 65,535 retain every original scalar. The trials use synthetic identities and the local deployment order. They do not qualify a public contract, an activation or a change to native signature policy.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
