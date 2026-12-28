# Native BLS votes at larger roster sizes

Checking one epoch of votes from 4,096 synthetic keys took eight local Ethereum transactions and 123,711,623 gas in total. The largest transaction used 15,720,161 gas, close to the experiment's 16 million gas ceiling. At 1,000 keys the same exercise used 30,802,529 gas across eight transactions.

This measures direct BLS verification and vote accounting under an assumed starting state. It does **not** prove a finalized checkpoint. The BLS measurement gives a reference for comparing other signature paths.

## What the test trusts

The [daily list test](population.md) pins synthetic roots for the stock Rule 1 schedule. The [driver](../../tools/r19/population_votes.py) recomputes the slot assignments and checks them against the native committee draw. It supplies the [EVM verifier](../../test/r19/population/PopulationVotes.sol) with the roster header and root, a hash of each ordered committee list, a network, source and target, and a commitment to the ordered vote items and their inclusion slots. Participation starts empty.

These are fixture inputs. The EVM checks the daily root preimage, but cannot derive the committee hashes or authenticate the inclusion log from that preimage. A bridge must independently establish the roster, schedule, seed, relevant state and ordered block bodies before relying on these checks. The synthetic keys have no real authority. Key registration and possession checks remain assumptions. Anyone can relay the same evidence. There is no extra group of signers.

## What ran

The [Rust test program](../../checked_schedule/stock_votes.rs) uses the same deterministic fixture keys as the roster generator. It derives them in memory and exports only public data. It signs native `ChainVote` digests with blst, round-trips the canonical `VoteItem` encoding and runs the Validator's `votes::apply` through its real `KeysBls` test adapter. The program constructs the minimum state for this exercise. It calls `ffg::step` before the late item and projects the following threshold check with `step_detail` and no new target weight.

* Each sample covers epoch 401, slots 3208 through 3215. The test omits the lightest active key assigned to the first seven slots, breaking ties by index. That choice favors reaching the threshold. It does not model arbitrary outages or a representative production roster.
* One item combines all committees present at a voting slot. The fixture covers all committees together or omits the item entirely. The verifier supports one item per block in this schedule. A native block can contain other distinct vote digests. It must reject a repeated digest in the same block.
* An item holds a 152-byte vote, a two-byte committee mask, a four-byte count length, one two-byte count per covered member and a 96-byte aggregate signature. For each covered position this implementation also sends the two-byte index, 73 bytes of roster metadata, 48 bytes of compressed public key and 96 bytes of affine coordinates. It sends another 192 bytes of affine signature coordinates per item.
* The verifier opens the ordered membership, checks each signer's key ID, validates the points and uses the [existing BLS library](../../test/r19/CheckpointBls.sol) and Prague precompiles. A count of two on one key contributes twice to the signature equation and one participation bit. Only an active key's first matching vote can add weight. A valid first inclusion with an incorrect source or target uses the bit and adds zero.
* The last vote can first arrive in slot 3216. Epoch processing runs before that vote. The added weight belongs to the previous epoch and becomes available at the next threshold check. The timing matters even with only six keys.

## Vote accounting

Write W for total weight, X for active weight and F for first-day weight. A weight `t` passes precisely when `6*t > 2*max(2*X, W-F)`. Equality fails. The minimum column is the smallest passing integer. Late weight is shown separately from the first threshold check.

| Keys | Absent weight | First inclusions | Active credits | Timely weight | Late weight | Combined weight | Minimum |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 1,700 | 5 | 3 | 4,800 | 1,600 | 6,400 | 5,401 |
| 32 | 1,121 | 31 | 28 | 592,588 | 53,822 | 646,410 | 431,688 |
| 128 | 1,121 | 127 | 116 | 2,205,088 | 199,600 | 2,404,688 | 1,603,873 |
| 512 | 1,121 | 511 | 463 | 8,569,244 | 967,559 | 9,536,803 | 6,358,617 |
| 1,000 | 1,051 | 999 | 906 | 16,716,831 | 2,250,684 | 18,967,515 | 12,645,711 |
| 1,601 | 1,051 | 1,600 | 1,450 | 26,417,252 | 4,192,764 | 30,610,016 | 20,407,379 |
| 2,000 | 1,051 | 1,999 | 1,810 | 33,169,528 | 5,049,351 | 38,218,879 | 25,479,954 |
| 4,096 | 1,003 | 4,095 | 3,712 | 68,448,712 | 9,590,749 | 78,039,461 | 52,026,977 |

The six-key sample passed only after carrying the late vote. The other seven samples passed at the first check. The driver compared the full participation bitmap, vote digest, first and credited counts and both weight totals with the native results after each of 61 items.

## Local receipt costs

Each transaction checks one actual signed item. Two local senders alternate submissions and check the same result before sending. Anvil runs Prague rules on chain 31337. The runner limits each transaction to 130,000 calldata bytes and 16 million gas. The native byte column counts only encoded items. Total calldata includes the full EVM evidence and ABI.

| Keys | Committees per slot | Transactions | Native bytes | Total calldata | Peak calldata | Total gas | Peak gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 1 | 5 | 1,280 | 5,300 | 1,060 | 1,526,216 | 332,756 |
| 32 | 1 | 8 | 2,096 | 13,856 | 1,732 | 3,135,068 | 425,119 |
| 128 | 1 | 8 | 2,288 | 34,848 | 4,356 | 5,981,446 | 780,204 |
| 512 | 1 | 8 | 3,056 | 119,584 | 14,948 | 17,039,102 | 2,178,238 |
| 1,000 | 1 | 8 | 4,032 | 227,616 | 28,452 | 30,802,529 | 3,929,002 |
| 1,601 | 2 | 8 | 5,234 | 360,480 | 45,284 | 48,362,869 | 6,165,175 |
| 2,000 | 2 | 8 | 6,032 | 448,544 | 56,068 | 60,122,022 | 7,652,680 |
| 4,096 | 3 | 8 | 10,224 | 911,648 | 113,956 | 123,711,623 | 15,720,161 |

The totals include storage and transaction costs. They exclude setup (1,956,910 to 1,957,006 gas per fresh deployment), the separate daily list check and the cost of authenticating history or proving an application claim. Each sample verifies a further inclusion at slot 3217 with no new weight. This control cost 289,386 to 14,950,437 gas and is excluded from the main totals. Redelivery after consuming the log fails.

The [contract tests](../../test/r19/population/PopulationVotes.t.sol) also reject incorrect key IDs, points, ordering, counts, committee masks, expired votes and stale delivery. Changed signed data fails BLS verification even when the test commits to that altered item. The tests cover strict threshold equality under both native denominators.

## Reproduce offline

Start with the [daily list export](population.md#reproduce-offline). Use the same local Validator clone at `756669ad3bce2bfc89af45da0f9fca295fac6674`. Set `WORK` to the directory that contains the daily list export and `VOTES` to a new directory outside the repository. The [vote generator](../../checked_schedule/stock_votes.py) builds in a fresh archive using cached dependencies. The output receipt file must be new.

```sh
python -B -m checked_schedule.stock_votes "$VALIDATOR" "$VOTES"
forge test --offline -j 2 --out work/population-vote-out --cache-path work/population-vote-cache --fuzz-seed 0x6529 --match-path 'test/r19/population/PopulationVotes.t.sol' -vv
python -B -m tools.r19.population_votes "$WORK/export" "$VOTES/export" --artifacts work/population-vote-out --output "$VOTES/receipts.json"
```

Two Windows builds of the generator had different executable hashes. Their source and archive hashes matched, and the eight public vote files were byte-identical. Across two runs, all 77 local receipts matched on calldata hashes and gas. That count includes eight deployments, 61 vote items and eight repeated inclusions.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
