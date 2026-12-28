# Advance again after a year of prepared rosters

The local verifier accepted each of epochs 131400, 131403 and 131406 as the base for another publication. Two Anvil test accounts alternated at every advance. No relay supplied a new source signature or changed the authorized day.

## Reproduce the comparison

Use the [stock build](../stock_link/README.md), Anvil 1.7.1 and the [Python dependencies](../../requirements-ci.lock). Run from the repository root. On Windows use the verified hidden runner and redirect both streams. Set `PUBLIC` to the sealed synthetic stock6529y export and `OUT` to the build's `work/foundry-out`. Use the retained [365-day reference](../stock_recovery/README.md) directory for `REFERENCE`. It must contain its pinned `run.json` and original transaction inputs. The report includes timings, so a new run has a different file hash. Choose fresh `LINKS` and `RUN` directories outside the checkout and inputs, with over 19.75 GiB free.

```text
python -B -m research.stock_series.links PUBLIC LINKS
python -B -m research.stock_series.replay PUBLIC OUT REFERENCE LINKS RUN
python -B -m research.stock_series.check REFERENCE LINKS RUN
```

The [source reader](links.py) scans the pinned day 366 history through slot 1054152 and checks the earlier seals and original three link hashes. It writes eight ABI files and `inputs.json`. For a given endpoint only the history opening from the accepted block changes. The separate proof from the authorized roster origin at height 1050960, epoch 131370 stays fixed. So do the proof from the endpoint to the parent and all nine signed frames. The [replay](replay.py) verifies both ancestors against the endpoint's history accumulator before submission.

The replay deploys the pinned contracts on a fresh local chain 31337. It mines the original 365 preparations in order and verifies their gas and calldata. The SHA-256 of the concatenated calldata, each preceded by its four-byte big-endian length, is `02124ed53e379c5137641744b408fb7195a37770a54b40a90a448a3faffb7fcf`. The route digest is `9efecde5c9fc251061693c0b267497cf74ddcea969365abf6ae8e4c05a174bc1`. The public checkpoint remains at genesis through this step.

Anvil restores the same prepared block and storage between comparisons. No restore occurs within a sequence. The final branch runs continuously through the fourth publication. The [offline check](check.py) rereads the mined inputs and checks the receipt summaries, ordered digests, preparation sequence, events, ancestry, relay changes and duplicate outcomes. Signature verification takes place in the EVM replay.

## Local Prague receipts

| Epochs through 131406 | Successful calls | Gas | Calldata bytes |
| --- | ---: | ---: | ---: |
| 131406 | 1 | 6,286,065 | 42,756 |
| 131400 → 131406 | 2 | 12,411,779 | 85,096 |
| 131403 → 131406 | 2 | 12,333,126 | 85,192 |
| 131400 → 131403 → 131406 | 3 | 18,397,338 | 127,500 |

The three calls together used 127,500 bytes. Each individual publication used at most 42,788 bytes. All four sequences reached the same block `0x202fbc8559aacf0c349fe15dc065a0994b5437eec07a83d990cf969f495dc7ec` and state commitment. Setup cost 11,879,126 gas and 55,951 bytes. The common preparations cost 2,307,252,222 gas and 15,626,036 bytes. These costs and the failed duplicates are separate from the table.

The first three signed windows end at slots 1051224, 1051248 and 1051272. Each simulated inclusion follows the corresponding sealed cut by 12 seconds. After the third advance the other relay published epoch 131727 at height 1053816 for an additional 6,088,781 gas and 42,660 bytes. Its support ends at 1053840. The simulation waits for the available cut at 1054152 plus 12 seconds for inclusion. The fourth endpoint belongs to the same native day as the earlier three. It tests continuity, without testing a fresh day or application expiry.

Each advance refused missing prior authority and missing accepted ancestry in read-only calls. After the first publication, the original genesis-based link also failed for each subsequent endpoint. A mined duplicate at the end of each sequence reverted, emitted no logs and left verifier storage unchanged. The four failures consumed 1,328,340, 1,314,620, 1,314,620 and 1,325,850 gas in table order.

## Scope

This synthetic history uses 30-second slots and native rules 1 through 18. The verifier checks the signed window and the realized finality record on its exact target. It assumes sufficient honest native target voters executed that state. It publishes only the earlier finalized endpoint. The source scan and pinned test genesis do not establish production trust. Simulated inclusion does not prove destination finality, freshness, sponsorship or permission to move assets.

[Long interruptions](../continuity.md#long-interruptions) · [Research index](../README.md)
