# Rule 20 signed inputs for 64 and 256 seats

The [reader](source.py) accepts the sealed 64e and 256f synthetic histories. It selects the roster size by the digest of the entire manifest. It checks each listed file against its digest and consumes every member. The [64e pins](../r20_turn64/pins.json) and [256f pins](pins.json) bind each bootstrap to a separate archive. The reader never takes the bootstrap or seat count from a relayer.

For each history the reader checks the scheduled rules, 22 rosters, 6,096 contiguous frames, 759 finalization records and two changes to weights. It checks the registration and roster openings at slots 5736 and 6024. Each native roster spans the full list, even though the key decoder handles only 32 entries per call.

The first block has no aggregate. Each later block includes one group from the preceding slot. At midnight the group still uses the previous day's roster. The reader checks its head, source and target roots and one count for each of the 8 or 32 voters. These two histories use immediate justification after startup. Gaps, delayed votes and changes to the ordered identities fall outside this comparison.

## Offline comparison

The [comparison](__main__.py) builds 19 common links and four more per route. Both routes select slots 5736 and 6024. The earlier route also selects 5768 and 6056. The later one selects 5776 and 6064. Each link selects slot E, opens the parent at E + 15 and uses eight frames from E + 16 through E + 23. Only E is the candidate checkpoint.

For each link the reader reconstructs the committee order, participation masks, proposer eligibility and eight primary draws. It compares the selected root with the native record at E + 16. In these trials all seats are active and none has first-day status. Seven committees supply 56 or 224 voters and must exceed two thirds of the total weight.

The output contains the Keccak digest of each encoded link. It predicts the V28 observation and tally hashes for each route. A separate check compares both 64e histories with the retained [V25 results](../r20_turn64/README.md), including all 23 observations and link digests per route.

The reader checks consistency of the sealed inputs. It relies on native execution and key registration. It does not verify the BLS signatures, establish remote finality, install a roster or submit a transaction. The destination must verify the evidence from its own trusted bootstrap.

## Results for 256 seats

All 256 weights changed at both fixes. The ordered public keys and accounts stayed the same. The reader matched 6,095 vote groups, including 21 midnight crossings. The table lists expected support from the first seven groups in each window.

| E | Record at | Support through | Credited weight | Total weight |
| ---: | ---: | ---: | ---: | ---: |
| 5736 | 5752 | 5759 | 33,030,024 | 37,907,456 |
| 5768 | 5784 | 5791 | 33,050,192 | 37,915,648 |
| 5776 | 5792 | 5799 | 33,499,192 | 37,915,648 |
| 6024 | 6040 | 6047 | 33,138,192 | 37,915,648 |
| 6056 | 6072 | 6079 | 33,382,360 | 37,923,840 |
| 6064 | 6080 | 6087 | 33,228,360 | 37,923,840 |

At slot 5793 the account at position 83 selected roster index 234. At slot 6081 position 227 selected index 96. Both use zero-based indices. These draws exercise high indices in both directions.

## Reproduce

Use the existing Python environment from the checkout root. Set `$Archive64` and `$Archive256` to the two sealed directories. Use a fresh output filename outside the checkout and archives for each run.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.r20_wide_input.test_source -v
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_wide_input $Archive64 --seats 64 --output ../finality/r20-wide-input/v28-64.json
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_wide_input $Archive256 --seats 256 --output ../finality/r20-wide-input/v28-256.json
```

The reports include three predicted V28 hashes per route. The reader applies SHA-256 to Python's `json.dumps(items, sort_keys=True).encode()`. The items are the 23 observation rows for `historyHash`, their tally arrays for `tallyHash` and their encoded link digests for `linkHash`. The complete reports have the following SHA-256 digests.

| Trial | Report SHA-256 |
| --- | --- |
| 64e | `5a5b42539d4e0fb1c4e25b833521bab95494e39079c6a095494169f90726c599` |
| 256f | `6be8cb74dfd5994621ecddcec9f4093581bd4c344429fcf850e26e7c3b4f0b45` |

The [unit tests](test_source.py) need no archive. They compare the shuffle with an existing implementation and cover bit order, unsupported widths, malformed groups, altered vote inputs and the midnight boundary.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
