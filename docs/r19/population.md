# Daily validator lists on the local EVM

With 1,601 keys, one transaction checked the full list for 6,075,221 gas. With 4,096 keys, four transactions checked it for 15,658,627 gas in total. A separate transaction checked a selected key and its position in the 4,096-key list for 47,620 gas.

These measurements cover **roster metadata only**. The [Solidity verifier](../../test/r19/population/Population.sol) assumes its caller already knows the correct daily root from an authenticated native history. The experiment pins nine synthetic roots. Anyone can supply an opening. A root provided by the caller cannot establish its own authority.

## What the checks establish

The [native generator](../../checked_schedule/stock_population.rs) uses the Validator's daily roster, weight and draw functions. It checks each list against its record. The test uses Rule 1, day 20747, 30-second slots, eight slots per epoch and an example seed for epoch 401. Some accounts have several keys. Every list includes first-day, active and inactive keys.

* `preimage` checks the seven native ABI words for the daily root. They are the tag hash, day, key count, Merkle sum tree top, total weight W, active weight X and first-day weight F. The method returns 224 bytes.
* `verify` reads every 73-byte row in ascending key ID order. A row holds a 32-byte key ID, a 32-byte account, an eight-byte big-endian weight and one flag byte. The only accepted values are 0 for inactive, 1 for first day and 2 for active. The verifier reconstructs each native leaf, every parent hash and sum, and W, X and F. An unpaired last node rises one level unchanged. The verifier keeps no copy of the rows.
* `append` checks 1,024 consecutive rows at a time, with a shorter final segment when needed. Each segment opens a subtree against the same root. The contract tracks the next offset, last key ID and running totals by root. Any sender can continue at that offset. Only a matching final segment and totals set `complete`. An unfinished list cannot count as a full opening.
* `member` checks a single row at a zero-based index and returns the weight of all preceding keys. Each sibling occupies 40 bytes, consisting of a hash and a big-endian weight. The index and current level width determine left and right siblings and skipped levels. For a draw over the full list in key ID order, the ticket belongs to this key when `before <= ticket < before + weight`.

The [measurement script](../../tools/r19/population.py) compared 100 native position proofs with the EVM results. It checked all 72 sample proposer tickets against the returned weight intervals. It also opened the first assigned committee entry in each sample. The EVM does not compute the committee shuffle, identify eligible voters or verify a filtered proposer draw. Single paths do not check global sort order or recount X and F.

The daily root does not encode the record's account count or roster-level flags. The Python comparison counts accounts separately. The EVM receives key IDs without public keys. It checks neither key possession nor the derivation of voting weights. Native finality, registration, signature checks and any application claim require separate evidence.

## Local transaction receipts

The experiment used Anvil with Prague rules on chain 31337. The local runner limited each submitted transaction to 130,000 calldata bytes and 16 million gas. These are experiment settings. Both large lists also passed as unsplit read-only calls, but exceeded the runner's calldata limit. Their rows below include all segment proofs and storage writes. The other rows use one stateless `verify` call each.

| Keys | Packed bytes | Transactions | Total calldata bytes | Total gas | Peak gas per transaction | Selected key gas |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6 | 438 | 1 | 740 | 49,033 | 49,033 | 33,010 |
| 7 | 511 | 1 | 804 | 52,163 | 52,163 | 34,290 |
| 32 | 2,336 | 1 | 2,628 | 146,601 | 146,601 | 37,440 |
| 128 | 9,344 | 1 | 9,636 | 508,577 | 508,577 | 40,300 |
| 512 | 37,376 | 1 | 37,668 | 1,955,208 | 1,955,208 | 43,300 |
| 1,000 | 73,000 | 1 | 73,316 | 3,798,620 | 3,798,620 | 44,730 |
| 1,601 | 116,873 | 1 | 117,188 | 6,075,221 | 6,075,221 | 46,190 |
| 2,000 | 146,000 | 2 | 146,920 | 7,663,127 | 3,937,091 | 46,326 |
| 4,096 | 299,008 | 4 | 300,944 | 15,658,627 | 3,939,178 | 47,620 |

Each selected-key measurement opens the first slot's sampled proposer in a separate transaction with 580 to 964 calldata bytes. A header check alone took 25,560 to 25,770 gas and 228 calldata bytes. These separate checks and the 1,101,371 gas deployment of the 4,845-byte runtime are excluded from the full-list totals. The receipts include transaction and calldata costs. They do not price data collection, proving or relay operations. The test caps lists at 4,096 keys.

## Reproduce offline

From the bridge root, use the project Python environment, Foundry and the cached Rust dependencies for the [export driver](../../checked_schedule/stock_population.py). Set `VALIDATOR` to a local clone containing commit `756669ad3bce2bfc89af45da0f9fca295fac6674` and `WORK` to a fresh directory outside the repository. The driver builds a local copy and writes synthetic JSON and binary records. The benchmark checks the ordered root digest before launching a new local chain. The receipt path must be new.

```sh
python -B -m checked_schedule.stock_population "$VALIDATOR" "$WORK"
forge test --offline -j 2 --out work/population-out --cache-path work/population-cache --fuzz-seed 0x6529 --match-path 'test/r19/population/Population.t.sol' -vv
python -B -m unittest -v tools.r19.population_test
python -B -m tools.r19.population "$WORK/export" --artifacts work/population-out --output "$WORK/receipts.json"
```

The [Solidity tests](../../test/r19/population/Population.t.sol) and [Python tests](../../tools/r19/population_test.py) cover odd carries, incorrect dates, flags, weights, totals, repeated or unordered keys, incorrect positions and incomplete lists. Two local senders take turns on the segmented checks. The benchmark also runs seven rejection checks on the seven-entry native example without charging them to the totals.

Two Windows builds of the native generator had different executable hashes. Their source and archive hashes matched, as did every exported list, position file and root. Both EVM runs produced the same calldata and gas measurements across all 50 local transactions.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
