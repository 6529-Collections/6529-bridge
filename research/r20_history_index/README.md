# Incremental native history openings

[HistoryIndex](index.py) consumes frames from the checked compact reader once. It stores the 128-byte context, transaction-section root and four-byte count for each height. It also keeps the hashes of complete subtrees. A request reads only the siblings needed for height A + 1, combines any incomplete right edge and checks the result against E. Odd nodes move up unchanged.

## Calling the index

Use the same clock, initial tuple and independently pinned bootstrap as the sealed reader. All roots, pins and accumulators are 32-byte values. The caller authenticates the prior and end checkpoints. Heights count blocks, so a skipped slot does not imply a missing height.

```python
from research.r20_history_index import HistoryIndex

index = HistoryIndex(clock, initial, pin)
index.extend(checked_frames)
witness = index.history(
    old_height,
    end_height,
    old_root=a_block_root,
    end_root=e_block_root,
    accumulator=e_state[15],
)
index.save(new_path)
```

For A at height zero, supply `initial[2]`. For E use the exact end block root and its committed `StateFields.txHistoryAcc`. A later append leaves earlier prefixes queryable. Use `index.count` before supplying a new suffix. A failed append leaves the last successful prefix intact. Use one writer per instance.

```python
index = HistoryIndex.load(
    saved_path,
    clock,
    initial,
    pin,
    count=saved_height,
    end_root=saved_block_root,
    accumulator=saved_state[15],
)
index.append(next_checked_frame)
```

The file stores 164 bytes per height plus the profile and tip header. Save to a fresh file. Restore checks the header against the external pins, checks the first parent against the anchor, rebuilds the tree and requires the expected accumulator over every record. Earlier block roots come from their successor contexts. The saved tip has no successor yet, so its root must match the external checkpoint.

Keep the original input checks. The index rechecks continuity, header and context fields, activation, transaction count, signature suffixes and the history accumulator at every append. It uses the [existing transaction leaf encoding](../r20_compact/source.py) with the checked reader's transaction IDs and signature bytes. It does not verify signatures, independently execute transactions, establish finality or authenticate a caller's choice of E. The [native history verifier](../../test/r19/state/NativeHistory.sol) still checks the witness.

## Measured costs

One local [measurement](report.json) used the [sealed reader](../r20_small39/replay.py) once per profile. Timings exclude archive loading and endpoint lookup. Both builders received the same frames. Each timed set includes the successive 48-slot openings starting at height 5448 and one opening from genesis. The rebuilding path ran once per pair. The indexed path ran 40 passes, comparing the exact bytes each time. Cold timing includes all frames through the archive tip.

| Profile | Frames | Build | Reload | Warm median / max | Rebuild median / max |
| --- | ---: | ---: | ---: | ---: | ---: |
| action-c | 5,840 | 1.069 s | 158 ms | 133 / 255 µs | 172 / 180 ms |
| turn-d | 6,096 | 1.051 s | 162 ms | 126 / 872 µs | 174 / 206 ms |

| Profile | Restart bytes | Build peak | Warm peak | Rebuild peak |
| --- | ---: | ---: | ---: | ---: |
| action-c | 958,093 | 2,307,501 | 7,623 | 642,953 |
| turn-d | 1,000,077 | 2,350,081 | 7,725 | 676,953 |

Peak values are additional Python allocation bytes from separate `tracemalloc` runs. The warm query starts with a resident index. For a single request the old builder uses less memory and needs no saved file. Its complete timed sets took 1.381 s for eight openings and 2.453 s for fourteen. These results concern local witness construction only.

## Repeat

Supply a parent directory containing the two sealed synthetic directories `action-c` and `turn-d`, plus a fresh work path. Use the verified hidden runner, child-local temporary storage and captured logs.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_history_index $Archives $NewOutput
```

The [checks](checks.py) compared 398 additional openings, including all four occupied transaction sections at heights 5768 through 5771. They exercised odd widths, power-of-two boundaries, both ends of the list, failed appends, wrong branches, height gaps, changed transactions and malformed restart files. They resumed at heights 5767 and 6059 and checked a further opening after appending the remaining frames. The [report](report.json) records the distinct cases, refusal labels, proof digests and sample counts. Timings vary between runs.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
