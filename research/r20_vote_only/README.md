# Conditional vote weight without permanent pages

On these three Prague runs, sending the weight rows with each bitmap cost less gas for up to thirteen selections per day. The cache began saving gas on selection 15 at 1,000 seats and on selection 14 at 2,000 and 4,096 seats. A cache reduced transaction input starting with selection two in every run. These comparisons exclude contract deployment.

## What the calculation checks

[VoteOnly](VoteOnly.sol) reads the [table interface](../r20_weights/IR20Roots.sol) for an immutable, previously authenticated day. Both methods require a separate trusted binding to the provider, consumer and any cache, including their deployed code and constructor inputs.

- `direct(day, mask, rows)` uses no permanent weight pages. It checks that the previous and current key hashes and counts agree, verifies Keccak of the ordered rows against the current weight digest, checks all flags and recomputes the three totals. The direct deployment has no cache address.
- `cached(day, mask)` uses the original [R20Weights](../r20_weights/R20Weights.sol) after its one-time `open` completes the same checks. Each selection loads the verified totals and all packed rows. Both methods run the same bitmap loop and [native threshold calculation](../../test/r19/native/NativeFfg.sol).

A row holds a big-endian uint64 weight followed by flag 0 for inactive, 1 for first or 2 for active. W sums all weights, X sums active weights and F sums first weights. The local limits are one to 4,096 positions and positive W. Zero is valid for individual weights. Bit `i % 8` of byte `i / 8` selects position i, with bit zero worth 1. The mask must have the exact length and zero unused high bits.

The result is the selected active weight C and whether `6*C > 2*max(2*X, W-F)`. An absent day reverts. A present day with X equal to zero returns zero and false. The caller chooses the mask. **A true result establishes only arithmetic for the supplied set.** It establishes no signatures, duties, inclusion, epoch, eligibility history, finality or authority over funds.

## Inputs and cost boundary

The synthetic 05, 06 and 07 windows predate 0c29. The [fixed provider](../r20_weights/Projection.sol) supplies projected digests for measurement. The run checks them against both ordered lists using the [pinned archive reader](../r20_list/fixtures.py). It excludes the cost of authenticating the provider, both lists, vote evidence and any checkpoint. It assumes the prior key digest is available. No legacy reconstruction or change of membership is priced here.

[Replay](__main__.py) checks each sealed suffix digest, the day 20747 roster root and the epoch 39 bitmap at slot 319 before slot 320. Every set position must match one of the vote indices included at slots 313 through 319 for duties 312 through 318. The sorted indices, bitmap bytes and native 0c19 record must agree. The Python sum, the recorded current weight and both Solidity results must agree. All three selected weights clear the threshold. All three electorates have W equal to X and zero F.

| Seats | Positions | Selected weight | W | First gas saving |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 875 | 224,152,080 | 254,872,500 | 15 |
| 2,000 | 1,750 | 859,684,509 | 980,745,000 | 14 |
| 4,096 | 3,584 | 3,536,549,646 | 4,030,384,128 | 14 |

Each method ran twice with different senders on its own fresh local Prague chain 31337. The runner checked identical calldata, successful receipts and equal gas charges, and compared the returned values by simulation. Each transaction had a 16 million gas allowance. The transactions had zero value. Refusal controls used read-only calls.

| Seats | Direct gas | Direct bytes | Open gas | Open bytes | Cached read gas | Cached read bytes |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 499,670 | 9,316 | 2,536,812 | 9,124 | 323,038 | 228 |
| 2,000 | 970,133 | 18,436 | 4,969,266 | 18,116 | 613,026 | 356 |
| 4,096 | 1,956,955 | 37,540 | 10,122,448 | 36,964 | 1,233,595 | 612 |

## Repeating the same selection

Each cell gives direct / cached. For k independent cold transactions, the direct total is k times the direct receipt. The cached total is one opening plus k times the cached read. The tables extrapolate the exact measured inputs and exclude batching. Different flags, bitmap bytes, providers or execution rules can change the crossover.

### Total gas

| Selections | 1,000 seats | 2,000 seats | 4,096 seats |
| ---: | ---: | ---: | ---: |
| 1 | 499,670 / 2,859,850 | 970,133 / 5,582,292 | 1,956,955 / 11,356,043 |
| 2 | 999,340 / 3,182,888 | 1,940,266 / 6,195,318 | 3,913,910 / 12,589,638 |
| 4 | 1,998,680 / 3,828,964 | 3,880,532 / 7,421,370 | 7,827,820 / 15,056,828 |
| 8 | 3,997,360 / 5,121,116 | 7,761,064 / 9,873,474 | 15,655,640 / 19,991,208 |
| 24 | 11,992,080 / 10,289,724 | 23,283,192 / 19,681,890 | 46,966,920 / 39,728,728 |
| 96 | 47,968,320 / 33,548,460 | 93,132,768 / 63,819,762 | 187,867,680 / 128,547,568 |
| 360 | 179,881,200 / 118,830,492 | 349,247,880 / 225,658,626 | 704,503,800 / 454,216,648 |

### Total transaction input bytes

| Selections | 1,000 seats | 2,000 seats | 4,096 seats |
| ---: | ---: | ---: | ---: |
| 1 | 9,316 / 9,352 | 18,436 / 18,472 | 37,540 / 37,576 |
| 2 | 18,632 / 9,580 | 36,872 / 18,828 | 75,080 / 38,188 |
| 4 | 37,264 / 10,036 | 73,744 / 19,540 | 150,160 / 39,412 |
| 8 | 74,528 / 10,948 | 147,488 / 20,964 | 300,320 / 41,860 |
| 24 | 223,584 / 14,596 | 442,464 / 26,660 | 900,960 / 51,652 |
| 96 | 894,336 / 31,012 | 1,769,856 / 52,292 | 3,603,840 / 95,716 |
| 360 | 3,353,760 / 91,204 | 6,636,960 / 146,276 | 13,514,400 / 257,284 |

### Separate deployment gas

Both deployments include the projection. The direct path adds one calculator. The cached path adds the page manager and a calculator bound to it. The projection takes 1,146 input bytes, the manager 3,695 and each calculator 4,247.

| Seats | Projection | Direct calculator | Page manager | Cached calculator |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 232,923 | 757,808 | 745,200 | 763,247 |
| 2,000 | 232,957 | 757,796 | 745,188 | 763,235 |
| 4,096 | 232,963 | 757,808 | 745,200 | 763,247 |

## Reproduce offline

Use [the repository dependencies](../../requirements-ci.lock), Foundry 1.7.1 and cached Solidity 0.8.37. From the checkout root, supply the sealed archive directory and a new external work directory with an existing parent. The [build](build.py) checks compiler outputs against the [pinned fingerprints](build.json) and the original page manager and projection. The [tests](VoteOnly.t.sol) cover strict threshold equality, zero and first weights, missing days, invalid programs, different keys, malformed masks, counts, flags, totals and overflow.

```sh
python -B -m research.r20_vote_only "$ARCHIVE" "$WORK"
```

The archive contains [five pinned list inputs per size](../r20_list/archives.json) in `seats-05`, `seats-06` and `seats-07`. The suffix inputs are `suffix.json` in `seats-05-through-320`, `seats-06` and `seats-07`. The runner uses local development accounts and has no remote endpoint option. It writes receipts by size and a deterministic `results.json` with runtime hashes, input pins and the above comparisons. Two fresh runs produced SHA-256 `216b46667f158e703ea30f72e948269837eca7c20d612e338f5db39c6dde6010` for that summary.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
