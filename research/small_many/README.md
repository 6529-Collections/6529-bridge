# Installing a larger signed trial from scratch

This [local experiment](__main__.py) uses the closed 2,000-seat and 4,096-seat histories. The [predecessor](../wide_small_prefix/README.md) checks the old authority before it allows the incoming roster. Both rosters have the same active seats and changed weights. The trial includes a synthetic registration rule and a projected successor state. It does not establish production readiness or Ethereum finality. The caller must independently pin the test bootstrap and verify the installed code and addresses. The compact history assumes native voters checked execution. A relay cannot select a new trust anchor.

## Registration

The [build](build.py) starts from the [1,000-seat modules](../small_pages/README.md). The grant hashes and opening heads would occupy 128,000 or 262,144 bytes together. The input limit is 125,000 bytes per transaction.

Anyone can supply a fragment. The [installer](install.py) sends 128 rows at a time in reverse fragment order. Each fragment contains the row hashes followed by the opening heads. The helper records the digest and the address of an immutable copy. A complete fragment occupies 8,193 bytes including the stop instruction. Direct calls to the helper use a separate namespace from the enrollment contract.

The contract accepts a list of digests and a proof of the old registration at slot 264. It reconstructs both arrays in full and checks them against the registration before storing the page hashes. They occupy 1,601 or 3,297 bytes in a single immutable copy. Each role page opens up to 40 consecutive seats against these hashes and the native IDs. The contract becomes ready only after a final order check over all three role keys per seat. A second sender can complete that check if the first sends an incorrect order.

| Seats | Fragments | Role pages | Rows in last page | Distinct keys |
| ---: | ---: | ---: | ---: | ---: |
| 2,000 | 16 | 50 | 40 | 6,000 |
| 4,096 | 32 | 103 | 16 | 12,288 |

## Signed delivery

The [link](../small_many_link/README.md) and [application](../small_facts/README.md) check every signed update. The successful inputs match the [ordered baseline](../ordered_delivery/README.md). A separate relay reconstructs the remaining 43 or 83 calls after the first relay stops at the 32nd signature of slot 316. The application reads a NIC total of 36 from one rater in the selected state at 296. The supporting target is at 312. Its votes qualify through 320.

| Seats | Missing seat | Before 312 | Inside 312 | Before 320 | Inside 320 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 14 | 855,247,218 | 124,839,027 | 859,684,509 | 121,060,491 |
| 4,096 | 7 | 3,553,660,605 | 475,476,960 | 3,536,549,646 | 493,834,482 |

Votes inside each boundary block arrive too late for the transition at its start. The separate [full duty test](checks.py) checks the 41 signed proposals and 41 randomness reveals in each trial. It also checks all 9,999 and 20,479 votes through slot 328. Those checks run apart from the measured delivery.

## Prague simulator

All modules use Solidity 0.8.37, the Prague target and 200 optimizer runs. The controls track 21 expected refusals per trial, including a second submission of the same terminal payload.

| Seats | Setup calls | Update calls | Setup gas | Update gas | Separate controls | Peak gas | Peak bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 219 | 82 | 337,218,144 | 281,326,119 | 45,171,466 | 10,717,981 | 73,924 |
| 4,096 | 423 | 154 | 654,448,655 | 698,932,850 | 59,581,686 | 13,159,282 | 74,180 |

## Amsterdam execution model

The local interpreter replayed the same unsigned journals from an empty contract state. Each transaction retained its original 16 million gas limit and the 125,000-byte input cap. The peak below is the largest charge before refunds. The successful totals exclude the 21 refusals.

| Seats | Setup gas | Update gas | Successful total | Separate controls | Peak gas | Update bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 1,723,639,040 | 408,137,272 | 2,131,776,312 | 65,047,122 | 15,496,999 | 5,339,784 |
| 4,096 | 3,289,586,463 | 782,708,615 | 4,072,295,078 | 80,761,401 | 15,608,391 | 10,903,624 |

The largest call at 2,000 seats installed the duty verifier. At 4,096 seats it installed the predecessor. The larger trial left 391,609 gas to spare on that call. Its first relay made 71 successful calls for 367,593,477 gas. The replacement finished the other 83 calls for 415,115,138 gas. Repeating the terminal input cost another 4,762,520 gas and the application rejected it. That charge is in the controls.

These figures measure gas and input sizes in the simulator. They exclude source work, transport and relay compensation. Passing each individual cap does not establish end-to-end delivery time or freshness at destination finality.

## How to reproduce

Use a hidden console at the repository root. Supply a new external `OUT` directory next to the frozen prefix, link, reader, pin and comparison directories. Set `N` to 2000 for archive 06 or 4096 for archive 07. Use the matching closed parent companion. Run the build once and the remaining commands for each size. Each rehearsal starts its own disposable chain 31337.

```sh
python -B -m research.small_many.build "$OUT" 4096 2000
python -B -m research.small_many "$N" "$OUT" "$ARCHIVE" "$COMPANION"
python -B -m research.small_many.checks "$N" "$OUT" "$ARCHIVE" "$COMPANION"
python -B -m research.small_many.report "$N" "$OUT" "$ARCHIVE"
```

[The report](report.py) checks every page against the sealed archive. The output includes the unsigned journal, operation receipts, source and runtime digests, and audit results. To compare a different gas schedule use the same call bytes from an empty contract state.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
