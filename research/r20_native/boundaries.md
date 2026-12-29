# Delivery time and reader recovery

## SetRecord on a shared clock

An application chooses an expiry when it approves an instruction. The interval has to cover finalization, checkpoint publication and execution on Ethereum. Start measuring the time left when the reader has all the evidence for the checkpoint. The receiver checks the timestamp of the Ethereum block that executes the instruction. The upper bound is exclusive.

The [portable SDK test](../../sdk/test/set-record.test.mjs) puts the source and destination on the same clock. At the first complete support slot, the three examples have 600,000, −1,799,999 and −1,800,000 milliseconds left. Only the first example is usable. It passes at 599 seconds of delay and expires at 600 seconds. The same event can appear under several state roots without renewing its validity.

The [signed action replay](action.md) uses a different interval. The [reader](boundaries.py) checks the finalized checkpoint against the archived realization and passes the observation and application proof to the [SDK](../../sdk/test/set-record-clock.mjs). The SDK pins each observation independently. In this replay the verifier records support at realization.

| Checkpoint slot | Realization slot | Milliseconds left |
| ---: | ---: | ---: |
| 5,776 | 5,792 | 252,600,107 |
| 5,800 | 5,816 | 245,400,107 |

Both observations authorize the same record at realization, 300 seconds later and in the last whole second before expiry. The first second at or after expiry fails. Swapping the two observations also fails. This tests authorization and call preparation against a signed synthetic history. It assumes publication by the chosen time and leaves transaction inclusion to the caller.

## Roster changes

All 21 handovers in the [turn receipt](turn_receipt.json) record old-roster authorization eight slots before activation. That gives 40 minutes on this 300-second clock. The last two changes exercise different kinds of updates.

| Fixing slot | Old roster finalizes the checkpoint | First successor slot | Members | Total weight |
| ---: | ---: | ---: | ---: | ---: |
| 5,736 | 5,752 | 5,760 | 6 → 5 | 138,456 → 118,040 |
| 6,024 | 6,040 | 6,048 | 5 → 5 | 118,040 → 118,200 |

The reader saves its history index immediately before and after each of the three blocks in each row. It reloads each saved index against the pinned block root and history accumulator, then reads through the block after activation. All 12 restarts reproduced the uninterrupted reader's four history proofs for the fixing block, realization, last incumbent block and first successor block.

On every read the checker opens the finality record (`0c1a`), verifies both ordered lists against their commitments (`0c17`) and checks the proposed handover (`0c29` version 2). Substituting yesterday's list fails for both transitions. The comparison assumes the original signed branch and its pinned bootstrap. It exercises the history reader. A full Validator restart would also have to recover execution and consensus state.

## Reproduce

The regular tests use the published [action receipt](action_receipt.json), turn receipt and portable proofs. Install the [test dependencies](../../docs/testing.md), then run these commands at the repository root.

```sh
python -B -m unittest research.r20_native.test_boundaries
cd sdk
npm ci --ignore-scripts
npm run build
node --test test/set-record.test.mjs
cd ..
```

The [summary test](test_boundaries.py) restores the recorded rows for both switches at each cut. It requires the fixing checkpoint, the old roster's finality observation and the last pre-activation tally. It drops each row separately and checks that the first successor block cannot supply the missing evidence. A slot with a different height falls outside this gapless fixture. The test assumes the recorded roster and checks timing only.

The additional checks require the original sealed synthetic histories. These archives are absent from the checkout. Set `ACTION_ARCHIVE` and `TURN_ARCHIVE` to the directories matching the respective receipts. The commands use existing frames and generate no new signatures.

```sh
python -B -m research.r20_native.boundaries delivery "$ACTION_ARCHIVE" | node sdk/test/set-record-clock.mjs
python -B -m research.r20_native.boundaries restarts "$TURN_ARCHIVE"
```
