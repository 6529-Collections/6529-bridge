# Make compact proofs from signed blocks

An operator with the signed synthetic blocks and daily inputs can build the same proofs as the first operator. The [observer](../../checked_schedule/native_stream.rs) uses the pinned Validator libraries to execute one branch. It checks the selected head and the finalized record against the local driver. It cannot choose between competing branches. This experiment gives no authority over assets.

## Choose the evidence

* In `stable` mode, read through the height in `stable.json`. The separate `tentative` directory contains later witnesses. Its `tip.json` names the current range. Ignore older files outside that range.
* In `compact` mode, [Builder](../../tools/r19/compact.py) reads `rows` and `openings`. The selected `height` and `head` in `tip.json` include witnesses after `finalizedHeight`. Only a finalized record can supply the application checkpoint. The [verifier](../../test/r19/compact/CompactLink.sol) checks the link from a separately accepted anchor.

Suppose native epoch 2 finalizes at slot 32. The compact proof needs the parent of slot 32, the block at 32 and the signed suffix through slot 40. The observer can provide that evidence when it accepts slot 40. The operator still has to check the parent, history, roster and votes. A missed boundary can prevent a direct link. The last two epochs of a roster day cannot use this direct step across days. See [roster changes](state-costs.md#what-if-the-first-roster-change-arrives-late).

## Prepare a local copy

Use the [offline setup](../../README.md) and a local Validator checkout with the commit selected by the [build wrapper](../../checked_schedule/run_native_history.py). The default is 300,000 protocol milliseconds per slot. Pass `--slot-ms 30000` to each command for the separate 30-second profile. Both profiles use eight slots per epoch and 18 scheduled rules. A faster wall clock does not change the signed protocol schedule.

Keep the following files in a local folder outside version control.

* `INPUT/genesis` holds the five public files `network-id`, `identities`, `roster`, `schedule` and `release-schedule`.
* `INPUT/days/D.bin` holds the synthetic TDH inputs for cycle day D. `INPUT/blocks/H.bin` holds each signed block from height 1 through H.
* Publish `INPUT/tip.json` by atomic replacement once all those blocks are present. Include `height`, `head`, `finalizedHeight` and `finalizedRoot`. Wait for the first positive finalized height.
* Obtain `INPUT/LIVE.json` independently. Pin `name`, `genesisRoot`, `releaseSha256`, `daysSha256` and `tdhFromSlot` set to null. To compute the day digest, process days in increasing order. For each day append its four-byte number, the eight-byte file length and the file contents. Use big-endian integers and SHA-256 over the concatenation. Check the digest of the exact pin file against the expected `LIVE_SHA256`.

Keep the Validator checkout, build workspace, inputs and outputs separate. Use new output directories for the first run. Run the [observer wrapper](../../checked_schedule/run_native_stream.py) from the bridge root. Replace the uppercase arguments with your own paths and digest.

```sh
python -B -m checked_schedule.run_native_stream VALIDATOR WORK INPUT INPUT/LIVE.json STABLE --mode stable --pin-sha256 LIVE_SHA256 --once
python -B -m checked_schedule.run_native_stream VALIDATOR WORK INPUT INPUT/LIVE.json COMPACT --mode compact --pin-sha256 LIVE_SHA256 --once
```

For a moving archive omit `--once`. Create `STOP` in the output directory to stop the observer. Remove it before resuming in the same mode. The observer replays from genesis on restart or a change to the tentative branch. It refuses a changed finalized prefix. Both height and slot must be below 51,840. A single jump can span at most one devnet day. The archive allows up to 4 MiB per block and 256 MiB in total.

## Read a consistent publication

Wait while `publishing` exists. Read the manifest bytes, check the guard again and prepare the proof. Recheck both the guard and the exact manifest bytes before using the result. Retry if either changed. A failed write can leave the guard in place. Resume the observer to complete the checks.

The compact manifest identifies each `publication` and advances `branch` on a change to the previously selected suffix. Discard tentative cached rows on a branch change. The observer publishes a new roster only after the block fixing that roster finalizes. It retains earlier lists. The [local consumer](../../tools/r19/compact_delivery.py) checks the bootstrap, days, records, endpoints and file digests. Its local receipt times do not measure public Ethereum inclusion.

## Compare with a closed replay

Use a frozen archive. Generate separate [vote evidence](../../checked_schedule/run_native_evidence.py) and [state openings](../../tools/r19/compact_input.py) from the same pinned branch. The closed pin adds `height`, `head`, `finalizedHeight`, `finalizedRoot`, `finalizedEpoch`, `recordSha256` and `historySha256`. Hash the eight-byte big-endian length and bytes of each block in height order. Use the same trusted inputs and [history checks](../../checked_schedule/native_history.rs) for both exports.

The [comparison](../../checked_schedule/check_native_stream.py) takes the compiled `native_stream` executable under `WORK/target/release`, the archive, the closed pin and the two closed exports. It follows a short prefix, rewinds tentative blocks, restarts and checks the entire branch. Supply consecutive final records whose `seenAtHeight` values differ by at least four, plus a supported link. The example uses epoch 2. The test works on a disposable copy and needs no running node.

```sh
python -B -m checked_schedule.check_native_stream OBSERVER INPUT PIN.json VOTES OPENINGS --pin-sha256 PIN_SHA256 --epoch 2
python -B -m unittest checked_schedule.run_native_stream_test
```

Compare the manifest and checkpoint roots with an independent source. Matching files alone cannot authenticate the starting checkpoint or show that an unavailable history is recoverable.

[Rule Set 19 studies](README.md) · [Documentation](../README.md)
