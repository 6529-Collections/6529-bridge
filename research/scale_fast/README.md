# Adding previously checked public points

For nine native ballots from 13,796 synthetic validators, [FastVote](FastVote.sol) used **37,098,269 gas**, down 70.46% from the [PageVote](../scale_points/PageVote.sol) reference. Both needed the same 68,292 input bytes. Installation still costs about 561 million gas. A single checkpoint costs less with the [original uncached verifier](../../test/r19/scale/UnitVote.sol).

## What changed

FastVote uses the same ABI, roster, key checks, page contents, duty order, exact signed item, result cache and final signature check as PageVote. It changes how the verifier combines public points.

1. Scan the 16-bit counts in the authenticated draw order, 16 at a time and then the exact remaining count fields. The signature starts immediately after the last count.
2. If every count is zero or one, skip omitted members and add the checked public points using the Prague G1 addition precompile. Pass the sum with scalar one to the existing [CheckpointBls.verify](../../test/r19/CheckpointBls.sol).
3. If any count exceeds one, use the entire original multiscalar multiplication (MSM) path. Each nonzero count contributes one participant. The scalar affects signature verification only.

The fast path uses a 256-byte buffer for the running sum and next point. At a duty size of 1,725 the original allocation is 276,000 bytes. The [Solidity tests](FastVote.t.sol) measured 288 and 276,032 bytes respectively including the length word. These figures describe one buffer. Each call still allocates other memory. A single point needs 160 bytes in the original path and the new check cost 520 more gas per one-signer ballot.

## Matched local receipts

Each trial used a fresh local Prague chain, one roster and separate verifier deployments. The client compared the exact transaction input hashes, both relay roles, participant counts and events. Every native ballot used counts zero or one. The six-key fixture has seven single-signer ballots. Each larger trial has nine signed ballots from duties 63 through 71 with one member absent in duty 65. Gas includes calldata.

| Validators | Input bytes | PageVote gas | FastVote gas | Saved | Peak FastVote ballot gas |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 4,956 | 1,854,552 | 1,858,192 | -0.20% | 265,495 |
| 1,000 | 10,692 | 11,084,678 | 4,872,213 | 56.05% | 541,541 |
| 11,781 | 59,268 | 107,404,850 | 31,994,703 | 70.21% | 3,556,040 |
| 13,796 | 68,292 | 125,597,530 | 37,098,269 | 70.46% | 4,123,282 |

Setup includes each verifier and all its point pages. Both options use the same independently checked roster and draws. These measurements exclude the shared roster, block and finality work, claims and relay operations.

| Validators | PageVote setup gas | FastVote setup gas | Extra setup gas |
| ---: | ---: | ---: | ---: |
| 6 | 2,174,331 | 2,336,643 | 162,312 |
| 1,000 | 42,345,999 | 42,508,472 | 162,473 |
| 11,781 | 479,182,151 | 479,346,403 | 164,252 |
| 13,796 | 560,829,842 | 560,994,427 | 164,585 |

The [earlier study](../scale_points/README.md) reports uncached UnitVote costs. Each first checkpoint below includes deployment, point installation when used and nine ballots. The break-even projections use nine fresh ballots per spaced checkpoint. Consecutive checkpoints share one boundary duty. The daily scenario repeats the measured costs for nine initial ballots plus 359 groups of eight, assuming stable keys.

| Validators | First UnitVote gas | First FastVote gas | Spaced break-even | Consecutive break-even | Projected gas saved at 360 checkpoints |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 34,002,694 | 47,380,685 | 2 | 2 | 8,751,208,519 |
| 11,781 | 353,430,964 | 511,341,106 | 2 | 2 | 101,882,030,161 |
| 13,796 | 412,882,593 | 598,092,696 | 2 | 2 | 119,197,515,087 |

## Repeated counts

A separate synthetic test combines two copies of the existing public aggregate for duty 65 using the standard library and Prague G2 addition. Counts become two for each signer and stay zero for the omitted member. Both verifiers accepted it with the original participant count. Keeping the original signature while changing the first participating count to two or the last to 65,535 produced `BadSignature` in both cases. The original native archive remains unchanged. The gas below is separate from the native trial.

| Validators | Doubled PageVote | Doubled FastVote | FastVote rejected 2 | FastVote rejected 65,535 |
| ---: | ---: | ---: | ---: | ---: |
| 6 | 264,904 | 265,550 | 242,752 | 242,764 |
| 1,000 | 1,226,947 | 1,229,756 | 1,206,690 | 1,213,218 |
| 11,781 | 11,930,437 | 11,957,621 | 11,930,561 | 11,962,382 |
| 13,796 | 13,952,800 | 13,984,537 | 13,956,206 | 13,997,234 |

The test harness also compared mixed counts with a direct MSM over the same normalized public points and scalars. It checked the first and last entries of 16-count words, a short tail and high-byte values. Only the test contract exposes this intermediate calculation.

## Timing

The numbers are median milliseconds over three fresh local runs. FastVote ran first in the second run. Simulation includes the two sender previews for each ballot. Receipt time runs from submission to the local receipt. Total wall time also includes Python parsing, RPC overhead and result checks. Each column uses its own median. Setup, redelivery and synthetic controls are excluded. Public-network latency and destination finality remain unmeasured.

| Validators | PageVote simulation | FastVote simulation | PageVote receipt | FastVote receipt | PageVote total | FastVote total |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 29.697 | 29.367 | 152.036 | 151.982 | 195.281 | 197.941 |
| 1,000 | 141.659 | 52.876 | 197.004 | 196.418 | 362.841 | 273.908 |
| 11,781 | 1,198.514 | 185.376 | 763.824 | 199.047 | 2,046.403 | 466.853 |
| 13,796 | 1,396.205 | 219.859 | 788.217 | 200.445 | 2,292.995 | 514.701 |

## Reproduce

Use the repository root, bridge Python dependencies, Solidity 0.8.37 and Foundry 1.7.1. Set `FOUNDRY_TEST` only for the research command. Expect five Solidity tests and seven offline Python tests.

```sh
python -B -m unittest -v research.scale_fast.test_fast
FOUNDRY_TEST=research/scale_fast forge test --offline -j 2 --match-path research/scale_fast/FastVote.t.sol --out work/fast-test --cache-path work/fast-test-cache
forge build --offline -j 2 research/scale_fast/FastVote.sol research/scale_points/PageVote.sol test/r19/scale/UnitRoster.sol --out work/fast --cache-path work/fast-cache
python -B -m research.scale_fast.benchmark work/fast --timing --check
```

The [runner](benchmark.py) defaults to the checked-in [six-key sample](../../fixtures/r19/native-votes.abi). To reproduce a scale result, replace `ROWS` with the separate closed synthetic export directory containing `profile.json`, `rosters.json` and rows `1.json` through `72.json`.

```sh
python -B -m research.scale_fast.benchmark work/fast ROWS --timing --check
```

`--check` compares each verifier’s ordered receipt fingerprint covering the action, calldata hash, gas and byte length. `--timing` uses three fresh chains and requires identical non-timing results. `--receipts` retains individual transaction details. The [Python adapter](measure.py) uses the same `bind` and `verify` calls as the earlier study with FastVote registered under its own name.

## Limits

The local chain ID must be 31337. Eligibility is restricted to the same synthetic active, non-first, unit-weight Rule 1 roster as PageVote. A consumer must pin the new implementation separately and authenticate the native anchor, roster, seed, signed inclusion, source, target, first participation and finality. Synthetic count controls do not establish native inclusion. A prechecked ballot never awards credit by itself. These BLS results do not predict post-quantum costs or authorize any asset movement.

[Validator set costs](../continuity.md#validator-set-costs) · [Research index](../README.md)
