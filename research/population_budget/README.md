# Cost of checking BLS votes from large rosters

**UnitVote cost least for a single checkpoint. Both caches paid for themselves at the second spaced checkpoint in the model.** With 13,796 validators, a fresh FastVote installation and one update used 767.6 million gas. The work specific to an update used 55.8 million of that total. Reloading the public keys every day changes which method costs least for a daily update.

The local [consumer](../../test/r19/scale/UnitLink.sol) accepts one advance from genesis to height 48. Only that first advance, its preparation, a refused duplicate and a state read have receipts. All further updates, daily changes and gap costs below are **workload projections**. The separate [six-key study](../../docs/r19/state-costs.md) uses a different verifier, source clock and payment contract. No gas values carry over from that study.

## Measured work

Each row uses the same signed history as its peers of that size. Gas includes transaction data. Shared work deploys the factory and opening helper. Installation deploys UnitLink with its helpers and loads the roster and any point pages. Refresh covers two epoch draws, preparation of nine ballots, nine signature checks and one successful advance. Cold gas sums those three columns.

| Keys | Method | Shared gas | Installation gas | Refresh gas | Cold gas | Cold calls | Refresh calls |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | UnitVote | 5,153,225 | 19,397,493 | 38,791,041 | 63,341,759 | 26 | 21 |
| 1,000 | PageVote | 5,279,600 | 60,072,699 | 17,537,247 | 82,889,546 | 22 | 12 |
| 1,000 | FastVote | 5,558,660 | 60,726,764 | 10,677,822 | 76,963,246 | 22 | 12 |
| 11,781 | UnitVote | 5,153,225 | 122,096,138 | 374,577,740 | 501,827,103 | 111 | 84 |
| 11,781 | PageVote | 5,279,600 | 599,607,496 | 130,215,848 | 735,102,944 | 98 | 12 |
| 11,781 | FastVote | 5,558,660 | 604,686,216 | 48,578,046 | 658,822,922 | 98 | 12 |
| 13,796 | UnitVote | 5,153,225 | 141,179,782 | 437,364,097 | 583,697,104 | 123 | 93 |
| 13,796 | PageVote | 5,279,600 | 700,338,831 | 151,743,256 | 857,361,687 | 111 | 12 |
| 13,796 | FastVote | 5,558,660 | 706,244,526 | 55,752,250 | 767,555,436 | 111 | 12 |

At 13,796 keys the cost moves between installation and ballot preparation. These are receipts from the integrated builds. Their gas can differ slightly from standalone benchmarks.

| Gas by operation | UnitVote | PageVote | FastVote |
| --- | ---: | ---: | ---: |
| Consumer deployment | 9,835,803 | 9,945,787 | 10,189,498 |
| Roster entries | 131,343,979 | 131,343,979 | 136,520,826 |
| Point pages | 0 | 559,049,065 | 559,534,202 |
| Two draws | 19,048,368 | 19,048,368 | 11,549,412 |
| Ballot preparation | 408,859,504 | 0 | 0 |
| Nine verifications | 2,359,362 | 125,597,530 | 37,104,443 |
| Advance | 7,096,863 | 7,097,358 | 7,098,395 |
| Refused repeat, separate | 2,142,740 | 2,142,740 | 2,142,740 |

* [UnitVote](../../test/r19/scale/UnitVote.sol) prepares public points in slices per ballot. Counting only the last verify call misses 81 preparation transactions here.
* [PageVote](../scale_points/README.md) installs checked coordinates in immutable pages for that ordered roster. It combines the points with the signed counts.
* [FastVote](../scale_fast/README.md) adds checked points for zero or one counts. Larger counts take another path. This integrated build also uses the [size-aware draw](../scale_draw/README.md), so the saving includes both changes.

At this size a FastVote refresh used 142,800 input bytes across 12 calls. UnitVote took 2,662,772 across 93. Each measured call fit 16 million gas. None of the three refresh totals for this size fits that limit in one transaction.

## Annual workload

Assume 365 days and 1,440 divided by the interval in minutes for the daily number of deliveries. The table uses 5 gwei per gas and an illustrative 0.0001 ETH for data, compute and operations per delivery attempt. It charges shared work once and installation each day. Figures are ETH per year for direct updates, rounded to two decimals.

| Keys | Method | 15 min | 30 min | 60 min | 240 min | 1,440 min |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,000 | UnitVote | 6,835.12 | 3,435.27 | 1,735.35 | 460.41 | 106.26 |
| 1,000 | PageVote | 3,185.69 | 1,647.67 | 878.67 | 301.91 | 141.70 |
| 1,000 | FastVote | 1,985.11 | 1,047.98 | 579.42 | 228.00 | 130.38 |
| 11,781 | UnitVote | 65,852.38 | 33,037.61 | 16,630.23 | 4,324.70 | 906.49 |
| 11,781 | PageVote | 23,911.63 | 12,502.97 | 6,798.64 | 2,520.39 | 1,331.99 |
| 11,781 | FastVote | 9,617.96 | 5,360.77 | 3,232.17 | 1,635.73 | 1,192.27 |
| 13,796 | UnitVote | 76,887.37 | 38,572.53 | 19,415.10 | 5,047.03 | 1,055.90 |
| 13,796 | PageVote | 27,867.07 | 14,572.61 | 7,925.38 | 2,939.95 | 1,555.11 |
| 13,796 | FastVote | 11,060.22 | 6,174.57 | 3,731.75 | 1,899.63 | 1,390.71 |

The [model](model.py) computes integer wei for every row at 1, 5 and 10 gwei effective. For example, hourly FastVote at 13,796 keys costs 747.05, 3,731.75 and 7,462.62 ETH respectively. At 5 gwei one losing operator per delivery brings that to 3,826.48 ETH. Each loser shares the on-chain preparations and pays for the measured failed repeat plus its own off-chain attempt. Competing preparations, claims, payments, withdrawals and standby costs are outside the model. Sponsor credits transfer value between parties and add no system cost.

## Rollover and recovery

The JSON compares five assumptions. The examples use 13,796 keys, FastVote, one delivery daily and 5 gwei.

| Scenario | Work charged | ETH per year |
| --- | --- | ---: |
| `daily` | Shared once, 365 installations, 365 refreshes | 1,390.71 |
| `dailyExtraOldLink` | Also one extra old-day refresh at each of 364 boundaries | 1,492.21 |
| `dailyKeepPoints` | Daily installation with point pages charged only once | 372.36 |
| `singleInstall` | One installation for the whole year | 105.34 |
| `coldEach` | All deployment, installation and refresh work for every delivery | 1,400.83 |

`daily` assumes one scheduled update can carry the next day's authorization. The model uses a fresh consumer as a proxy for new daily helpers. It leaves the cost of proving the transition unknown. Retaining coordinates requires authenticating the new roster, checking the full key order and proving that the coordinates still match. The point reuse case omits those additional checks to isolate potential savings. The [separate order experiment](../scale_points/README.md#changed-weights) did not verify new weighted votes. The single installation case illustrates the error from ignoring daily changes. Neither case justifies carrying voting power or old ballots forward.

For a gap crossing N days, `gapWork` assumes a loaded old roster and charges N installations plus N refreshes. Each intermediate update has to authorize the next day. Add one old-day refresh if the accepted state lacks the first authorization. Seven crossings in the example take 5,333,977,432 or 5,389,729,682 gas respectively. If the old electorate never finalized a required handover, stop. No amount of repeated work supplies that evidence.

## Proof limits

The fixtures use local Prague chain 31337, Rule 1, day 20746 and active unit weights with no first-day exclusions. Each trial pins one genesis and one roster. Slots last 30 seconds. Eight slots form an epoch. Duty 65 lacks one voter. The signed frames at 64 through 72 include duties 63 through 71. The final duty enters after the transition at 72. Timely support before that transition was 874, 10,307 and 12,070 respectively. The accepted state is height 48. A separate StateFacts read opens its finality record.

The verifier relies on native key registration and honest execution by counted voters. It checks the specific finality path, signed frames, votes and state openings. It does not replay the entire chain. The receipts cover no later roster, weighted duty, skipped slot, post-quantum signature or Ethereum finality wait. Each projected update assumes two fresh draws and nine fresh ballots. The requested intervals describe workload only. No test establishes delivery latency or continuous service.

## Reproduce

From the repository root, both commands use the standard library. The second prints JSON. The inputs in [receipts.json](receipts.json) record each action group as transaction count, total gas, input bytes and maximum gas in one transaction. The model pins the SHA-256 of the compact JSON with keys sorted.

```sh
python -B -m unittest -v research.population_budget.test_budget
python -B -m research.population_budget
```

For the optional [archive comparison](extract.py), install the bridge Python dependencies and point the command at the separate closed reports. Each size N uses `scale-test-N-4.json`, `cached-N-1.json` and `fast-N-1.json`. The comparison checks the [ordered receipt digest](../scale_cached/__main__.py), native ballot identities, participation counts, roster and advance input hashes, root and state claim. The compact inputs alone cannot reproduce the signed histories or execute the contracts.

```sh
python -B -m research.population_budget.extract ../finality
```

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
