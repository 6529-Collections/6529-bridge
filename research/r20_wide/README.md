# Wider Rule 20 rosters in V28

This local experiment measures the same native handover with two ways of storing daily weights. The controller is specific to local chain 31337 and one synthetic genesis. The tests use no external RPC, wallets or funds. Only the native evidence supplies voting authority.

## What changes

The [builder](build.py) derives both versions from the exact V26 source tree with [V27's split deployment and page transport](../r20_small64/README.md). The local deployment creates ten modules and then the controller. The controller binds every module by address and runtime hash. The builder compares the full storage layouts for the four modules that execute in the controller. It checks the [four build digests](compiled.json) at compilation and before replay. Each digest covers the bootstrap, module commitment, all eleven creation and runtime hashes and their lengths. The same layout shares runtime code across the two genesis profiles. Consumers must check the bootstrap as well.

The [roster transform](transform.py) allows up to 256 positions. First-inclusion masks, the parent's participation and the four lookback masks each have 256 bits. The proof reader checks the exact byte count against each day's authenticated list and rejects high bits beyond the count. An absent lookback stays distinct from an all-zero opening. Eligibility follows ordered key IDs across a day change. The proposer draw uses the eligible keys' current weights. The backup rule excludes all positions of the primary's account.

Each of eight slots has one committee. At 256 seats each committee has 32 positions, the maximum in the original grouped vote verifier. The two checked epoch shuffles use one byte per position and live only for the current update. A stable merge sort orders keys by account, preserving ID order for ties. It packs 256 indices into eight words. The contract looks up proposer IDs by binary search on the strictly ordered, verified list.

Each immutable identity page starts with STOP followed by up to 32 rows of 192 bytes each. The row contains a 32-byte key ID, a 32-byte account and a 128-byte padded point. Anyone can cache pages. A successful stage alone grants no authority. Installation still checks the complete list against the authorized weighted root, including ordered IDs, compressed keys, affine points, accounts, weights, flags and sums. It reconstructs every page and checks its code hash. The trials each have one distinct identity list across all days.

The storage control uses daily arrays. The [packed variant](packed.py) instead writes a fresh data contract during each successful installation or reuse. Its runtime is STOP followed by one big-endian 64-bit weight and a flags byte per seat. It retains zero weights and the full 64-bit range. The first and active flags are disjoint. Only active weight earns vote credit. The controller checks the runtime hash and reads the rows by index. A 256-seat page has 2,305 bytes. This consumes permanent state each day.

For reuse, the outgoing roster must authorize the new root. The verifier requires both native openings under the selected old checkpoint, the Rule 20 plan at `0c29` version 2 and the matching `0c17` roster. It verifies the exact day, schedule, activation, count, ordered compressed-key and account digest, nine-byte rows and total, active and first weights. A different key or account requires a fresh list opening. An approved reuse continues to reference the original identity pages. Both variants enforce verifier version 28.

## Proof boundary

The calendar has 288 slots per day, 300 seconds per slot, eight slots per epoch and 20 scheduled rules. The reader checks the sealed native history. The contract checks each selected signed window and transaction-history ancestry. For a selected slot E the parent is at E + 15, realization is at E + 16 and support ends at E + 23 before midnight. The same-day requirement and exact signed evidence remain mandatory. Only E is published as the selected checkpoint. The experiment assumes native execution, roster derivation, possession checks, native finality safety and a validating honest signer in each counted endorsement. It provides no authority over assets or other profiles.

There are 23 updates and 22 list operations. Both routes open the first 20 lists in full. Each of the last two handovers either opens the entire list again or proves the ordered identities are unchanged and supplies the new weights. The two posting schedules use slots 5,768 and 6,056 or 5,776 and 6,064. Each later selected slot follows the old roster fixes at 5,736 and 6,024.

The [replay](run.py) checks the installed table, pair commitment, account ordering and each packed page against the native rows. It checks observations and support for every signed window. Two callers alternate page submissions. After page one a duplicate submission and an interrupted install must both revert. The head and table must remain unchanged before another caller resumes. Other controls cover premature and late reuse, missing or altered evidence, wrong or incomplete lists, stale rows, duplicate installations and losing checkpoint submissions. The [comparison](compare.py) requires equal inputs, outcomes, senders, nonces, returned data and logs for all post-deployment transactions. It compares all selected roots, participation windows, draws, tallies and observations. The 64-seat route also compares to V26, accounting for the observation's version field.

## Prague, 64 seats

These are fresh zero-value Anvil receipts. Totals include successful deployments, pages, installs and updates. Failed controls are additional calls. The per-call caps are 16 million gas and 125,000 input bytes.

| Posting offset | Last two lists | Array gas | Packed gas | Packed peak update |
| ---: | --- | ---: | ---: | ---: |
| 8 | Full | 246,748,428 | 234,210,232 | 7,053,480 |
| 8 | Reuse | 243,100,389 | 230,456,856 | 7,056,154 |
| 16 | Full | 246,859,980 | 234,274,357 | 7,086,789 |
| 16 | Reuse | 243,211,941 | 230,520,981 | 7,089,463 |

Both schedules matched the independent native history predictions. Packed deployment cost 18,767,512 gas, up 148,479 over arrays. The two identity pages cost another 2,792,960 in both layouts. The first install fell from 2,780,615 to 2,370,085. The last two reuses fell from 951,854 and 951,894 to 488,657 and 488,694. The first seven committees supplied 56 votes in each selected window. At both Rule 20 handovers all 64 seats were eligible for the ordinary proposer draw.

## Genesis comparison, 256 seats

The [origin](origin.json) records the profile and bootstrap pinned before voting and the later seals for the manifest and block stream. The first native roster has 256 active keys with total weight 20,544,000. One full install takes 122,980 input bytes, leaving 2,020 under the lab limit. The Prague setup costs below exclude both refusal controls.

| Operation | Arrays | Packed |
| --- | ---: | ---: |
| Eleven creations | 18,619,057 | 18,767,536 |
| Eight identity pages | 11,172,044 | 11,172,044 |
| First list | 11,334,620 | 9,729,833 |
| Total | 41,125,721 | 39,669,413 |

The [Amsterdam model](meter28.py) replays exact calls in memory using the execution-specs interpreter at `16898000911c1e3caa57be08509536c10ae92d3e`. These are simulated gas charges. The synthetic local environment uses explicit senders, zero fees, empty access lists, a 199,999,619 block allowance and 16 million gas per call. Each new contract adds 120 state bytes plus its runtime. Each new nonzero slot adds 64 bytes. The model charges 1,530 gas per state byte.

The array control failed the clean 16 million install. A separate diagnostic repeated it from the same prestate with 24 million available. It consumed 19,605,200 and added 94 slots. Only that clean diagnostic permits a higher limit. Packed installation passed at 16 million with 14,716,621 gas and 20 slots. Packed creations cost 129,938,784 and eight pages cost 78,529,068. The 20 successful setup calls totaled 223,184,473. Deploying Checks was the most expensive call at 15,603,244. The refused duplicate and interrupted install cost 412,568 and 7,885,720 separately.

## Prague, 256 seats

The [sealed archive reader](../r20_wide_input/README.md) checked 6,096 frames and 759 finalization records. Every route reproduced the [predicted V28 observations, link digests and tallies](predicted.json). Each layout completed four runs from genesis. Each run had 64 successful calls, including all eleven deployments and eight identity pages. The 256 weights changed twice. The ordered keys and accounts stayed fixed.

| Posting offset | Last two lists | Array gas | Packed gas | Packed input bytes | Packed peak update |
| ---: | --- | ---: | ---: | ---: | ---: |
| 8 | Full | 528,473,458 | 476,797,091 | 3,657,658 | 10,564,956 |
| 8 | Reuse | 511,466,742 | 459,495,886 | 3,421,050 | 10,564,517 |
| 16 | Full | 528,554,562 | 476,866,157 | 3,657,658 | 10,597,414 |
| 16 | Reuse | 511,547,846 | 459,564,952 | 3,421,050 | 10,599,032 |

Packing the later reuse route saved 51,982,894 gas (10.16%) after paying 148,479 extra for deployment. The 20 packed full installations cost 194,607,640 gas, the 23 signed advances 232,876,802 and the two reuses 1,070,031 and 1,070,899. Each reuse carried 4,676 input bytes. Reopening the full list for each of the last two days cost 9,730,409 per install. The later reuse route also paid 17,626,966 gas and 512,304 input bytes for 20 intentionally refused calls. Of these, the duplicate stage cost 224,510, the interrupted install 7,089,833 and the losing updates 1,129,700 and 1,128,160.

Each selected window counted 224 seats from seven committees. All 256 positions were eligible for the Rule 20 proposer draw. The later schedule exercised account-order draws at slots 5,793 and 6,081. Zero-based sorted positions 83 and 227 selected original indices 234 and 96 respectively.

| Selected slot | Record at | Support through | Counted weight | Active weight |
| ---: | ---: | ---: | ---: | ---: |
| 5,736 | 5,752 | 5,759 | 33,030,024 | 37,907,456 |
| 5,768 | 5,784 | 5,791 | 33,050,192 | 37,915,648 |
| 5,776 | 5,792 | 5,799 | 33,499,192 | 37,915,648 |
| 6,024 | 6,040 | 6,047 | 33,138,192 | 37,915,648 |
| 6,056 | 6,072 | 6,079 | 33,382,360 | 37,923,840 |
| 6,064 | 6,080 | 6,087 | 33,228,360 | 37,923,840 |

## Reproduction

The controller runtime Keccak is `a0058a9bc8789de742248224ae8664946181ffcf1d776d84f6bf805a7a1b17bf` for arrays and `c9efa1aa72651e5940787871d880560fb7f04c6e8f8fb708efb2a9d9afd21c14` for packed rows. Each layout checks a different bootstrap per archive. The 256-seat setup requires `047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83`. The 64-seat setup requires `d146996448f796fe840561eae3b688a344da1091167315bf0acc59d3e990c2cf`.

The table gives SHA-256 over each complete Prague comparison after parsing and re-encoding as `json.dumps(result, sort_keys=True).encode()`. These summaries cover both posting offsets and both delivery modes. They omit block hashes, local timestamps and transaction hashes.

| Seats | Comparison digest |
| ---: | --- |
| 64 | `b1792129695e83c28e6d30102c8ac8f12c52ec9b466f5797b61c3353398488ce` |
| 256 | `4deb90c77bedae385784f1869a107fced49f078ee798f7cd5a981cceea2ed84c` |

Use the repository's offline Python environment, the local V26 source and reference receipts, and the closed synthetic archives. Run each command through the verified hidden runner. Use a fresh scratch directory for every output. The build and replay take explicit paths. The Amsterdam runner reads `R20_LAB_ROOT` for the local interpreter and `R20_V28_OUTPUT` for a dedicated working directory. `$W` denotes that working directory. `$V` is the original V26 result directory containing the `fast` source tree and reference reports. Use the two sealed archive directories as `$A64` and `$A256`. `$Python` is the project interpreter.

```powershell
python ../run.py $Python -B -m research.r20_wide.build "$V/fast" "$W/b64" 64
python ../run.py $Python -B -m research.r20_wide.build "$V/fast" "$W/p64" 64 --packed
python ../run.py $Python -B -m research.r20_wide.run $A64 "$W/b64" "$W/s64" $V 64
python ../run.py $Python -B -m research.r20_wide.run $A64 "$W/p64" "$W/r64" $V 64
python ../run.py $Python -B -m research.r20_wide.compare "$W/s64" "$W/r64"
python ../run.py $Python -B -m research.r20_wide.build "$V/fast" "$W/b256" 256
python ../run.py $Python -B -m research.r20_wide.build "$V/fast" "$W/p256" 256 --packed
python ../run.py $Python -B -m research.r20_wide.edges "$W/p256" "$W/edge"
python ../run.py $Python -B -m research.r20_wide.genesis $A256 "$W/b256" "$W/arrays" --clean
python ../run.py $Python -B -m research.r20_wide.genesis $A256 "$W/p256" "$W/packed"
$pin = (Get-FileHash "$W/arrays/setup.json").Hash.ToLower()
python ../run.py $Python -B -m research.r20_wide.meter28 "$W/arrays" $pin "$W/meter-array" --setup
$pin = (Get-FileHash "$W/packed/setup.json").Hash.ToLower()
python ../run.py $Python -B -m research.r20_wide.meter28 "$W/packed" $pin "$W/meter-page" --setup
python ../run.py $Python -B -m research.r20_wide.run $A256 "$W/b256" "$W/s256" $V 256
python ../run.py $Python -B -m research.r20_wide.run $A256 "$W/p256" "$W/r256" $V 256
python ../run.py $Python -B -m research.r20_wide.compare "$W/s256" "$W/r256"
$pin = (Get-FileHash "$W/r256/reuse-16/run.json").Hash.ToLower()
python ../run.py $Python -B -m research.r20_wide.meter28 "$W/r256/reuse-16" $pin "$W/amm"
python ../run.py $Python -B -m research.r20_wide.compare "$W/s256" "$W/r256" --amsterdam "$W/amm"
```

The [edge tests](edges.py) cover index 255, cached and fresh permutations, all 256 positions, maximum uint64 weight, active and inactive rows, first flags, length bounds and repeated writes. They exercise storage and assignment functions in isolation. They never authorize a checkpoint. Full receipt records depend on local block times. The comparison checks stable evidence, results and gas.

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
