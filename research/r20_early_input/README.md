# Early support on two signed histories

All 22 checkpoints on the [V31 route](../r20_catchup/README.md) reached the native threshold one slot before the original end of the window. The sealed 256f and 1024g inputs use 300-second slots and change weights without changing membership. These timings apply to the two synthetic histories.

The [reader](source.py) shortens the evidence for each of the 21 daily handovers and for the application checkpoint at 6064. It checks the ancestry path from the previous selected checkpoint, including the direct step from 5736 to 6024. The [comparison](report.py) checks the next roster root and activation slot against each subsequent day. It also rebuilds the direct application history proof from genesis to 6064.

## Which state the votes support

E is the checkpoint selected for publication or handover. The parent at E + 15 supplies the old finality state, checkpoint roots, participation and random mixes. T at E + 16 records E as finalized. The [step](votes.py) runs before the votes inside T. The group from T minus one counts toward the previous target only. Its members cannot add credit to the new target.

At T, the reader verifies native absence proofs for T's new checkpoint entry and participation. It then checks each subsequent inclusion against the scheduled committee, the first participation bitmap and the current target in the signed state. It checks each frame's primary proposer and the finality record. Each of the six timely groups adds 32 distinct voters on 256f or 128 on 1024g. For both trials the total and active weights coincide and no member has first-day status. The strict native test reduces to more than two thirds of total weight.

| E on 256f | Total | T + 5 | T + 6 | Original T + 7 |
| ---: | ---: | ---: | ---: | ---: |
| 264 | 20,544,000 | 12,958,000 | 15,601,000 | 18,091,500 |
| 5736 | 37,907,456 | 24,067,160 | 28,317,592 | 33,030,024 |
| 6024 | 37,915,648 | 23,382,280 | 28,256,736 | 33,138,192 |
| 6064 | 37,923,840 | 23,711,400 | 28,632,880 | 33,228,360 |

| E on 1024g | Total | T + 5 | T + 6 | Original T + 7 |
| ---: | ---: | ---: | ---: | ---: |
| 5736 | 544,845,824 | 340,545,640 | 410,223,368 | 476,524,096 |
| 6024 | 544,878,592 | 345,940,120 | 411,338,944 | 482,212,768 |
| 6064 | 544,911,360 | 329,371,600 | 400,453,520 | 471,663,440 |

The returned link keeps T through T + 6 and replaces proof index 8 with the actual finality opening at T + 6. The old final frame and its proof play no part in the choice. Support at 6086 for T6080 makes E6064 the application candidate. E6064 is then 6,600 seconds old on the source clock. Neither 6080 nor 6086 becomes a new finalized checkpoint. A roster approved at a daily fix still takes effect at its scheduled slot, two slots after the shortened evidence ends.

On 256f the complete encoded links total 723,360 bytes, down from 778,272. On 1024g they total 776,032 bytes, down from 835,168. These counts exclude transport framing and transaction overhead. Earlier availability of a single link does not make all 22 slots of savings cumulative for a caller processing an existing archive.

## Scope and reproduction

Use `shorten(link, loaded)` with the standard installed-list link and the result of the [sealed reader](../r20_large_input/README.md). It returns the link, zero-based offset from T and counted current weight. The reader assumes native execution and the authenticated bootstrap. The destination must still authenticate the roster, verify signatures and independently check finality, support and ancestry. This offline comparison prepares expected values only. It performs no submissions.

Run from the checkout root with the existing hidden offline runner, the pinned 256f archive and a new external output file.

```powershell
python ../run.py ../.venv/Scripts/python.exe -B -m unittest research.r20_early_input.test_source -v
python ../run.py ../.venv/Scripts/python.exe -B -m research.r20_early_input $Archive256 $Output --controls
```

The expected report SHA-256 is `47cfb8a4f85357d6049c2cb4304f76bb3ca1bac7e54cadca353f51491d098e13`. It includes all selected roots, old and new link digests, expected observations, per-slot credit, masks and prior authorizations. The [archive controls](controls.py) truncate each history at T + 6 and repeat the comparison. All 22 attempts ending at T + 5 fail. They also test wrong openings, missing proof material, ancestry changes and substituted frames. A separate test reaches 28,926,736 at slot 5798 for E5776 on 256f. It stays outside the main route and its digests.

For 1024g, set the archive path and use `--seats 1024 --controls` with a fresh output path. Its expected SHA-256 is `8e03dc71134a0a84afef5e76cda8a6e45822d1636448dfefb0786046efb72c1d`. The separate E5776 test reaches 401,102,944. Both archives reconstruct the same 22 links from the truncated prefixes as from the full histories. The [routine reader](../r20_routine_input/report.py) checks the extra application windows between daily changes.

[Source records and authority](../rule20.md#source-records-and-authority) · [Research index](../README.md)
