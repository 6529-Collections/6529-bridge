# Trial 04 registered BLS prefix

This offline rehearsal starts with one pinned synthetic genesis. A fresh Prague chain with ID 31337 verifies all 287 old blocks and their grouped votes. The old electorate finalizes height 264 at height 280. The contract then reaches the exact parent at height 287 and opens the authorized incoming list. Later grants and signatures need their own verification.

## Reproduce

Use the [pinned Python dependencies](../../requirements-ci.lock), Foundry 1.7.1 and a cached Solidity 0.8.37 compiler. From the repository root, point `ARCHIVE` at the public Trial 04 synthetic prefix and choose a new `WORK` outside the checkout and archive.

```sh
python -B -m unittest research.seats_prefix.test_prefix
python -B -m research.seats_prefix "$ARCHIVE" "$WORK"
```

The [builder](build.py) checks [input hashes](sources.json) after CRLF to LF normalization. It derives the source in `WORK` and compares [three creation and runtime template pairs](build.json). The [reader](source.py) checks the [archive digests](pins.json) over the exact input bytes. The profile digest was fixed before voting. The later pins identify a reproducible branch. The [replay](replay.py) uses zero-value calls and the fresh Anvil development accounts. It accepts no RPC address, signing input or remote chain.

The command writes `prefix-04.abi`, `receipts.json`, `summary.json` and compiler artifacts in `work/foundry-out` beneath `WORK`. The 770,368-byte ABI has SHA-256 `bdea7fa398026bb153bd178e2d31c2f6de015e661294a59175c4205e76ca73a6`. It contains the genesis tuple, old entries, incoming entries and frames in [prefix order](../../tools/r19/shs_prefix.py). The Python function `package(archive)` returns these four components. It checks framing, history and commitments without conferring finality.

For a combined rehearsal, create a fresh [Lab](../../tools/r19/shs_cost.py) with the artifact path returned by `build(work)`. Call `install(lab, archive)` once. Its result contains the four byte strings `plan`, `head`, `anchor` and `roster` plus the incoming integer `weights` in native order. The lab retains the deployed `BlsWindow` address, ABI and receipts. A later stage can set `lab.out` to its own artifact directory.

## Scope of the change

The [original window](../../test/r19/shs/BlsWindow.sol), its relay and the native signature verifier remain unchanged. The generated copy of the [roster library](../../test/r19/native/NativeRoster.sol) allows up to 64 entries. Its original account-order word stores 32 one-byte positions. The derived library skips that packing for larger lists and refuses their use with rule 3 or later. Only rules 1 and 2 apply here. Neither uses the account-ordered proposer draw.

Each of the 286 grouped votes contains eight counts of one. The committee mask covers eight positions. The relay maps each position back to a native key ID before recording participation. Python opens the old list in two groups for public key decoding, checks ordering across the midpoint and recomputes one sum tree for all 64 keys. Each complete list enters the EVM in a single call. The [boundary tests](test_prefix.py) exercise positions 0, 31, 32 and 63.

## Observations

The enrollment argument to the constructor is zero, selecting registered mode. The checkpoint fixes the roster at 264. It remains unauthorized through 279. The reader checks the native roster and registration records under 264 and the native finality record under 280. An exact roster root, a submitted opening or this prefix alone cannot authorize subsequent SHS use.

At height 279 the epoch 34 participation bytes are `0xefbbbfddffffff7b`. Each byte uses its low bit first. The 56 participants supply weight 1,842,500 of 2,064,000. The transition at 280 uses the preceding tally. The next vote completes participation for epoch 34 after the transition. The incoming list contains 64 active seats with weight 2,204,448.

The local verifier compares every relayed root with its native counterpart. At heights 263, 264, 272, 279, 280 and 287 the rehearsal also compares native finality fields and both epochs of participation across all 64 positions. It checks positive state openings and compares empty participation directly against replay. The parent root is `0xb9067f11f1c39a05561dd5c380f7deea3152eedd059c681f94f85c330a51db8b`.

| Local Prague operation | Receipts | Input bytes | Gas charged |
| --- | ---: | ---: | ---: |
| Constructor including its children | 1 | 43,774 | 9,095,641 |
| Old roster | 1 | 30,820 | 12,304,802 |
| Relay all old blocks | 27 | 708,748 | 310,800,117 |
| Incoming roster | 1 | 30,820 | 12,304,826 |
| Total | 30 | 814,162 | 344,505,386 |

Two fresh local runs agreed on each input hash, event, status and gas charge. The largest transaction used 13,040,362 gas under a 16,000,000 limit. These measurements include calldata. They exclude local previews, read calls and all work after opening the incoming list. Native execution and key possession remain Validator responsibilities. The rehearsal checks one branch without fork choice or rollback.

[Direct verification](../signatures.md#direct-verification) · [Research index](../README.md)
