# Direct delivery with ordered role keys

[The adapter](__main__.py) starts a fresh lab with [packed successor weights](../reweight_prefix/replay.py). It uses [ordered key installation](../ordered_roles/install.py) before running the [original delivery logic](../thousand_delivery/__main__.py). The application still uses [32-signature pages](../slice_link/README.md) and the original [receipt checks](../thousand_delivery/audit.py).

The trials assume unchanged membership, all active weight and no first-day weight. They use the previously signed synthetic history, its five parent openings and a projected successor state. The source validates the experimental role registration. No new signer approves an update. This experiment establishes neither a general roster transition nor live Ethereum finality.

## What reached the application

The compact predecessor authenticates the registration in slot 264, realized at 280. The signed link selects slot 296. The state at slot 312 reports its finality. By slot 320 the link has the qualifying native votes for that target. The application checks the direct NIC total under the selected root and reads 36 from one rater. The report preserves all three roots separately.

The threshold here requires strictly more than two thirds of active weight. A vote included inside a boundary block cannot contribute to the transition at its start.

| Seats | Minimum | Before 312 | Added in 312 | Before 320 | Added in 320 | Absent seat and weight |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1,000 | 169,915,001 | 223,339,605 | 31,332,894 | 224,152,080 | 30,720,420 | 0 with 200,001 |
| 2,000 | 653,830,001 | 855,247,218 | 124,839,027 | 859,684,509 | 121,060,491 | 14 with 658,755 |
| 4,096 | 2,686,922,753 | 3,553,660,605 | 475,476,960 | 3,536,549,646 | 493,834,482 | 7 with 1,246,563 |

The first relay stopped after 32 signatures at slot 316. Another process read the signed archive and progress coordinates. It rebuilt 23, 43 and 83 remaining calls respectively. A second sender finished each run. The successful update inputs and recovered bytes matched both earlier sliced runs. All 21 controls per run reverted, including resubmission of the exact terminal payload by the other sender.

## Gas on the local Prague simulator

| Seats | Deployments | Old proof and rosters | Role enrollment | Update and NIC | Successful total | Failed controls |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 27,729,643 | 84,178,777 | 48,931,010 | 125,880,063 | 286,719,493 | 40,656,969 |
| 2,000 | 26,954,767 | 162,952,615 | 123,979,232 | 258,060,628 | 571,947,242 | 42,692,726 |
| 4,096 | 26,985,494 | 328,997,591 | 254,771,512 | 651,628,496 | 1,262,383,093 | 55,785,380 |

Deployment costs cover the five constructors and the calls that start the seat book and proof helper. Data page creation stays in the phase that installs those pages. The successful total excludes refusals. The largest transaction used 12,484,351 gas. The largest input was 74,180 bytes. The totals span many calls.

Against the earlier compact sliced runs, successful delivery saved 117,829,953, 240,990,151 and 494,153,338 gas. The update alone cost 99,364 more at 1,000 seats and saved 4,683,816 and 9,705,835 at larger sizes. These figures exclude source work, operator overhead and future fee changes.

## Reproduction

Run the module once per seat count with a fresh output directory under the local artifact root. The module uses sibling artifact directories for the existing reweight prefix, ordered roles, sliced link and application. Pass the closed archive and matching parent companion for each trial. Each run starts its own disposable chain 31337.

```sh
python -B -m research.ordered_delivery "$OUTPUT" "$ARCHIVE05" "$COMPANION05" 1000
python -B -m research.ordered_delivery "$OUTPUT" "$ARCHIVE06" "$COMPANION06" 2000
python -B -m research.ordered_delivery "$OUTPUT" "$ARCHIVE07" "$COMPANION07" 4096
python -B -m research.ordered_delivery.report "$OUTPUT"
```

Each directory contains the unsigned calls, receipts, audit and refusal inputs. [The report](report.py) compares against the two frozen baselines with the corresponding relay order. It records separate charge categories, the measured handoff, source and runtime hashes, and SHA-256 digests for the three journal files. Use the archived call bytes for another gas schedule and preserve the bootstrap, addresses and order.

[Duty assignment and signing keys](../signatures.md#duty-assignment-and-signing-keys) · [Research index](../README.md)
