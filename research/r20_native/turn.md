# Six keys followed by five

This signed synthetic trial covers 22 days on the 300-second clock. The [recorded input hashes](turn_receipt.json) bind the genesis profile, closed manifest and block archive. The archive includes no user transactions. It exercises the full reader on a single local branch.

## Reproduce the comparison

Follow the [local replay prerequisites](README.md). Use the project Python environment from the repository root. Use the verified hidden launcher on Windows and capture both output streams. Replace `SEALED` with the sealed archive directory and `WORK` with a new external build directory. Use a fresh external file for `RECEIPTS_JSON` on a volume with more than 19 GiB free.

```text
python -B -c "from research.r20_native import turn, build; clock, pin, _ = turn.preflight('SEALED'); print(build.build('WORK', clock, pin))"
python -B -m research.r20_native.compare_turn SEALED CLOSED_SHA BLOCKS_SHA WORK/work/foundry-out --receipts RECEIPTS_JSON
```

Use the values of `closedSha256` and `blocksSha256` in that order. The first command needs only the pinned profile and five genesis files. The second checks the sealed inputs and runs the full reader on a fresh local chain with ID 31337. It prints one JSON report and saves individual receipt metadata in the external file.

For a separate consumer, call `turn.load(directory, turn.PROFILE, closed_sha256, blocks_sha256, turn.PIN)`. The result uses the [same six fields as the signed action replay](action.md). Pass it to `turn.install(lab, source, stops=(), batch=8)` to obtain observations, authorities, signed heads and verified realization slots.

## What changes

The reader checks every signed block in order. Each successor list needs a finalized commitment from the old roster before activation. The comparison checks the resulting membership against the synthetic daily wallet inputs only after the signed replay. It relies on native execution to derive the roster and weights.

| First slot | Keys | Active weight | Old checkpoint | Finality recorded |
| --- | ---: | ---: | ---: | ---: |
| 5760 | 5 | 118040 | 5736 | 5752 |
| 6048 | 5 | 118200 | 6024 | 6040 |

The last six-key roster had active weight 138456. The departing key occupied index 3 and had weight 20576. Its duty at 5754 appears in 5755. A different key occupies index 3 on the next day. The reader tracks participation by key ID across the change.

At slot 5759 the current tally is 116880. The vote for that final old slot adds 21576 only after the transition inside 5760. At 6047 the current tally is 94432. The last vote adds 23608 inside 6048. Both votes count under their original duty lists. Neither contributes to an earlier authorization.

The test submits the previous roster and a list with a changed weight at both switches. It also repeats the terminal signed block. Each refusal must leave the accepted state intact. The report lists refused gas separately from accepted gas. Application proofs under the finalized roots require their own checks.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
