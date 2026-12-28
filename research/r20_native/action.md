# Rule 20 signed action replay

Use the [recorded input hashes](action_receipt.json) and the [full replay prerequisites](README.md). The synthetic chain has six active keys, eight slots per epoch and 288 slots per day. The trial uses 300-second slots. Rule 20 starts at slot 5472. The first 20 daily apply items fall within the 5840 signed blocks. The next one falls outside this history.

## Reproduce locally

Run these commands from the repository root with the project Python environment. On Windows use the verified hidden launcher and capture both output streams. Replace `SEALED` with the sealed archive directory. Use a new external directory for `WORK` and a fresh external file for `RECEIPTS_JSON` on a volume with more than 19 GiB free.

```text
python -B -c "from research.r20_native import action, build; clock, pin, _ = action.preflight('SEALED'); print(build.build('WORK', clock, pin))"
```

The build checks the pinned profile and five genesis files, compiles the rule schedule into the reader and pins the body verifier's runtime hash. Supply the two SHA-256 values from `closedSha256` and `blocksSha256` in the recorded input hashes.

```text
python -B -m research.r20_native.compare_action SEALED CLOSED_SHA BLOCKS_SHA WORK/work/foundry-out --receipts RECEIPTS_JSON
```

The test uses a fresh local chain with ID 31337. It prints a JSON summary and saves the individual receipt metadata outside the source tree. Relay calls contain up to eight blocks. Each available state opening and each transaction ends a batch. The report excludes the refused duplicate of the last frame from its successful gas total and finality comparisons.

## What the checks cover

The importer checks every file in the sealed manifest. It compares the original transaction bytes with the body, binds each result to the signed header and checks resource use and fees against signed limits. The four calls propose, approve, execute and repeat the same action. The repeat has nonce 3, code 8712 and detail 65536. The native chain charged it 2293000000000000 fee units. The receipt records native fees separately from local EVM gas.

The reader checks the signed headers, body commitments, randomness and native votes. It counts first participation and applies native finality in order. Each roster requires prior authorization by the old electorate. The last handover uses the commitment at slot 5736, finalized at 5752 before activation at 5760. Slots 5776 and 5800 first appear as finalized at 5792 and 5816 respectively.

The test compares all 727 finalizations, 862 post-genesis finality values and all 122 available proofs at the first block recording finality. It relies on native validators for transaction execution and signer authorization. It does not execute the application state machine or deliver an action to a destination.

## Reuse the archive

`action.load(directory, action.PROFILE, closed_sha256, blocks_sha256, action.PIN)` returns the clock, bootstrap pin, initial state, daily lists, frames and openings. Frames use height minus one as the index. The fields `frames.transactions` and `frames.finalizations` retain the export rows. Each `openings[slot][hex_key]` holds the raw state proof for the actual slot and lowercase key including the `0x` prefix.

Pass this tuple as `source` to `action.install(lab, source, stops=(), batch=8)`. The result includes observations by epoch, authorizations by day, heads by height and the slots of verified realization proofs. Applications must separately check the exact roster, registration and action proofs under the selected finalized roots.

[Applications](../rule20.md#applications) · [Research index](../README.md)
