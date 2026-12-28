# V34 continuation through a competing publication

This offline experiment covers one signed 256-member trial on the local chain model 31337. It measures the exact Prague inputs under a conditional Amsterdam interpreter, including the 14 constructors, all 22 split windows and the race between three callers. The limits remain 16,000,000 gas per transaction, 125,000 input bytes and 30,000,000 gas per block.

## Binding and scope

[The input reader](meter.py) verifies the build, summary, source receipts, deployment arguments, controller bytecode and all 116 input files. It uses the V32 interpreter driver with process-local bindings for the V34 source, storage keys and separate output. The transaction limits and alternate-caller checks are unchanged. The recorded maximum stop is 8. Every accepted first call supplies seven signed frames and stops at index 4. Each continuation then supplies the three frames at indices 4 through 6.

[The independent decoder](evidence.py) checks each full proof, both native points, the original link-array digest, exact terminal opening, the saved memo and the hashes of the three signed frames in order. It recomputes the tail and progress tag from the short packet and compares the event to the first caller's receipt. It also verifies the parent seed, finality openings, six credited voting groups, daily roster roots, application ancestry and observations. For all 22 windows five groups were insufficient and six were sufficient. The target for slot 6064 was slot 6080 and support was measured through slot 6086.

[The audit](audit.py) checks the actual logs, return bytes, storage updates, fees and refusal selectors. It independently reconstructs malformed inputs including a truncated or changed digest, each altered point, an altered opening, a changed signed frame, omitted, additional or reversed frames and a full link supplied at the wrong offset. It also checks wrong rows, truncated memo, stale ancestry, duplicate preparation and duplicate publications. The two preview calls use the pre-publication state, alternate senders and a 300-second delay. Both previews are discarded and excluded from transaction totals.

The interpreter revision is `16898000911c1e3caa57be08509536c10ae92d3e`. It models execution with synthetic actors, no RPC, no fee payment, zero value and no sender recovery. The checks apply to the pinned branch and its verifier. The model cannot establish live availability, Ethereum finality or the earliest qualifying slot for a different distribution of voting weight.

## Reproduction

Use the verified hidden launcher with one low-priority CPU, captured output and noninteractive input. Set `R20_LAB_ROOT` to the existing lab directory containing the pinned fork model and `R20_REVIEW_ROOT` to the local review directory containing `frames34`. Create a fresh `meter34` directory in that review directory and keep child-only temporary files under it. The output budget is 10 MiB with more than 8 GiB free.

Run the meter once. Supply its independently retained SHA-256 of `race/result.json` as `$Digest` to the audit. To check the existing result use only the second command with a new comparison filename.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_frames_meter.meter
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_frames_meter.audit $Digest comparison.json
```

| File | SHA-256 |
| --- | --- |
| frames34/w1/build.json | `e3e63af9eae7355cd170b5ba19783ff49dfbfdac4720bfd9a4da1d9204e13b36` |
| frames34/race34/summary.json | `46718cfa4accf3dccbc13565da01224c4e551db16ce11c2168fab229f3973154` |
| frames34/race34/race/run.json | `63ae2389afa4040fb81cca4f86f839657c84ae88f67c54cef9d8ab6393669568` |

[Destination verifiers](../rule20.md#destination-verifiers) · [Research index](../README.md)
