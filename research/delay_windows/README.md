# Stock proofclock delivery windows

Use this opt-in offline measurement to compare two local delivery screens against a closed, independently replayed 30-second synthetic history. It reads no gateway, running node, wallet or RPC. It does not publish anything.

## Running the measurement

From the repository root with Python 3.10+ and the repository's eth-hash backend, run the fast tests and measure a sealed prefix.

```sh
python -B -m unittest research.delay_windows.test_windows
python -B -m research.delay_windows PREFIX --receipt RECEIPT.json --out NEW_DIRECTORY
```

Pass another sealed prefix as a second positional argument to compare a longer branch, including a day transition. Each input is measured independently. Omit `--receipt` when the receipt sample is unavailable or falls outside any supplied prefix. The receipt option expects the stock delayed experiment's `later-03.json` format. The output directory must be new and outside the prefixes.

A prefix contains `verified.json`, `archive/PIN-descendant.json`, the numbered signed `archive/blocks/*.bin`, and the native `evidence/` export with its summary, per-height rows, roster lists, record log and record bytes. The loader checks the stock genesis and release, digest of the pin, length-prefixed signed history, block roots, state commitments, roster totals, record bytes, native selection and observation coordinates. The native reader must report matching read-port and restart results.

**Trust boundary.** The measurement relies on the original native replay and an independently trusted seal, including its exported per-block vote and finality fields. It does not independently verify BLS signatures, state-tree openings, proposer duty, or EVM execution. The local eligibility count assumes the required proof material is available. A successful screen gives no authority to advance a checkpoint. Receipt comparisons match recorded fields and report recorded gas and sizes. They do not reconstruct calldata or re-execute the calls.

## Two local policies

E is a realized durable checkpoint. T is the block in which the source first realized E. H is the first block of a later epoch at which the native input weight supports T. P is T's actual parent. The terminal transition reads the previous block's weights before admitting the votes carried by H. Both screens recount active first-inclusion credit for T from the native trace and use the strict native threshold `3 * weight > max(2 * X, W - F)`.

- **V1** uses exact epoch starts for E, T = E+2 and H = T+1, with normal parent justification, both parent weights and direct terminal justification and finalization. It follows the local compact builder's exact H and vote-timing checks. The old destination contract can be more permissive about H. T must share E's roster day. H can enter a successor day with an authenticated handover.
- **Delayed** requires exact E and T with T in E+2 through E+4. H can be the first produced block after a skipped start at T+1 or T+2. Every intervening epoch must have an actual block. E through H must be on one roster day. The first test uses current-target weight. The second uses previous-target weight and its matching native justification bit. The latter permits a simultaneous newer justification. H and T remain witnesses for E.

Both screens begin with only the first roster authorized. An eligible selection from slot offset 2640 onward can authorize the committed next day's roster. The announcement and effective height must agree through the required same-day history. A connected walk cannot bootstrap a new day using that day's own voters. The separate timing screens also require an earlier qualifying handover. These are opportunity counts across all locally usable records, without a relayer spacing rule, transaction ordering or gas budget.

## Interpreting the results

Each input gets a numbered subdirectory containing three files.

- `summary.json` counts decisions per realized record, lag and age distributions, authorization, and time coverage. `localCounts` ignores whether a path from the initial day exists. `counts` also requires that path. The longest gap between supports excludes the trailing interval, shown separately as `tailAfterLastSupport`.
- `records.json` indexes both policies by durable epoch. `slot` is the actual block slot. When an epoch start is skipped, a durable record can point to the previous block, whose `blockEpoch` is earlier. `steps` shows each tested support boundary and pre-transition weight. `atH` samples the native history at H. `modelHPlus2` is a **simulation** two protocol slots later. A null sample means the archive ended first. A null `block` means that slot was skipped. `asOfHeight` and `observedAt` retain actual earlier evidence.
- `slots.jsonl` contains one sample per native slot, including missed slots, from 1 through the sealed tip. `event` is quiet if no new durable record appeared, independently of the availability of an older supported link. `decisions` records a new screen result. `durableStatus` describes the most recent native durable record pending or decided by that slot. `latest` is the newest supported selection so far. The age and lag of that selection continue increasing through outages. `status` reports the instantaneous screen, including stale support. This clock measures native protocol time, independent of wall-clock acceleration, polling or destination timestamps.

For a sample at slot S, C is the last durable record observed through S. The four **inclusive** local bounds use S−E ≤ 51 slots (1,530 seconds), C−E ≤ 3 durable epochs **and** ≤ 24 actual slots (720 seconds), and S−H ≤ 3 slots (90 seconds). `--max-age-slots` changes only the first limit. All other decisions remain visible. The H+2 model resamples C from the archive at that slot. It does not claim that any transaction was submitted then.

## Sealed slot 900 example

The signed history digest was `1108b289253b66b7b6bd0035269287c317ac1907cb613108676406d62550c705`. The 860 blocks yielded 103 realized records. Of 900 protocol slots, 797 brought no new durable record.

| Measurement | V1 | Delayed |
| --- | ---: | ---: |
| Locally eligible records | 83 | 95 |
| Eligible at H and separately at modeled H+2 | 83 | 95 |
| Slots within all four bounds | 332 | 376 |
| Maximum selection age at first support, slots | 24 | 48 |
| Maximum age of the last supported selection, slots | 228 | 95 |
| Longest consecutive stale interval, slots | 201 | 52 |
| Slots from last support to the end | 204 | 12 |

Ten delayed records needed the second support transition. The example shows why age at support and age between opportunities answer different questions.

| E | Selected slot | First realized slot | Earliest delayed H | C at H | V1 result |
| --- | ---: | ---: | ---: | ---: | --- |
| 86 | 688 | 712 | 728 | 87 | Realization came after E+2 |
| 87 | 696 | 728 | 744 | 90 | Missing expected parent justification |
| 88 | 704 | 737 | — | — | Missing expected parent justification |
| 89 | — | — | — | — | No realized record |
| 90 | 720 | 744 | 760 | 92 | Expected T start skipped |

E88 also fails delayed selection because T's first block was 737, after slot 736. Epoch 89 was justified and then skipped by finalization. For E87, T qualifies as a previous target at slot 744 and the same transition sets a newer current justification. C reaches both durable-lag limits exactly. For E90, C92 points to slot 735, giving a lag of 15 slots across two epochs. Records 94, 97 and 99 similarly point to slots 751, 775 and 791.

All ten recorded updates from E86 through E105 match the local delayed decisions, target, support, weight, endpoint and observation fields. On local Prague they used 84,695,528 gas and 439,144 calldata bytes in total, excluding duplicate calls and deployments. E85 and E107 are additional delayed opportunities outside that receipt interval. E108 lacks a second support boundary before the seal. The measured prefix ends on the first day. Handover tests use small synthetic rows until a longer sealed prefix is supplied.

[Evidence selection](../continuity.md#evidence-selection) · [Research index](../README.md)
